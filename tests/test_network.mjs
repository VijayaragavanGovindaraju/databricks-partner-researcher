import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { official, validateCandidates, run, preflight, companyIdentity, parseLLMJSON, evidenceSources, publishedPageText } from '../scripts/research-network.mjs';

test('only verbatim executive evidence on official domain is accepted', () => {
  const quote = 'Alice Kumar is Chief Executive Officer';
  const sources = [{url: 'https://example.com/team', text: quote}];
  const candidate = {ceo: {value: 'Alice Kumar', quote, url: sources[0].url}};
  assert.equal(validateCandidates(candidate, sources, 'https://example.com').values.ceo, 'Alice Kumar');
  candidate.ceo.value = 'Invented Name';
  assert.deepEqual(validateCandidates(candidate, sources, 'https://example.com').values, {});
  assert.equal(official('https://example.com.attacker.test', 'https://example.com'), false);
});

test('email belongs to company domain and generic identity tokens are insufficient', () => {
  const quote = 'Contact sales@databricks.com or info@acme.example';
  const sources = [{url:'https://acme.example/contact',text:quote}];
  const candidate = {email:{value:'sales@databricks.com',quote,url:sources[0].url}};
  assert.deepEqual(validateCandidates(candidate,sources,'https://acme.example').values, {});
  candidate.email.value = 'info@acme.example';
  assert.equal(validateCandidates(candidate,sources,'https://acme.example').values.email,'info@acme.example');
  assert.equal(companyIdentity('Global Solutions Databricks partner','Acme Global Solutions'),false);
  assert.equal(companyIdentity('Acme Databricks partner','Acme Nimbus Solutions'),false);
  assert.equal(companyIdentity('AcmeOther Databricks partner','Acme Solutions'),false);
  assert.equal(companyIdentity('Acme Nimbus Databricks partner','Acme Nimbus Solutions'),true);
});

test('first complete JSON object tolerates trailing prose and quoted braces', () => {
  assert.deepEqual(parseLLMJSON('```json\n{"value":"a { brace }"}\n``` trailing prose'),{value:'a { brace }'});
  assert.equal(parseLLMJSON('null'),null);
  assert.throws(() => parseLLMJSON('{"value":'),/complete JSON/);
});

test('source compression keeps late executive evidence and prioritizes role pages', () => {
  const quote = 'Imran Aftab, CEO & Co-Founder';
  const sources = [{url:'https://example.com/news',text:'general news '.repeat(20000)},
    {url:'https://example.com/about',text:'navigation '.repeat(20000)+quote+' biography'}];
  const compressed = evidenceSources(sources);
  assert.equal(compressed[0].url,sources[1].url);
  assert.ok(compressed[0].text.includes(quote));
  assert.ok(compressed[0].text.length<2500);
  assert.equal(validateCandidates({ceo:{value:'Imran Aftab',quote,url:sources[1].url}},sources,'https://example.com').values.ceo,'Imran Aftab');
});

test('former and future executive quote contexts are rejected deterministically', () => {
  for (const label of ['former CEO','previous CEO','ex-CEO','incoming CEO','future CEO','CEO-elect','will become CEO']) {
    const quote = 'Alice Kumar is the ' + label, url = 'https://example.com/team';
    assert.deepEqual(validateCandidates({ceo:{value:'Alice Kumar',quote,url}},[{url,text:quote}],'https://example.com').values,{},label);
  }
});

test('mailto addresses survive visible-text extraction without subject parameters', () => {
  const text=publishedPageText('<a href="mailto:info%40acme.example?subject=Project%20request">Email us</a>');
  assert.ok(text.includes('Email us'));
  assert.ok(text.includes('info@acme.example'));
  assert.equal(text.includes('Project'),false);
  const source={url:'https://acme.example/contact',text};
  const candidate={email:{value:'info@acme.example',quote:'info@acme.example',url:source.url}};
  assert.equal(validateCandidates(candidate,[source],'https://acme.example').values.email,'info@acme.example');
  assert.deepEqual(validateCandidates(candidate,[source],'https://other.example').values,{});
});

test('CSV covers pending partners and checkpoint resumes across limits', async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'partner-node-test-'));
  try {
    const input = path.join(directory, 'input.json'), output = path.join(directory, 'out.csv');
    await fs.writeFile(input, JSON.stringify([{company_name:'A',website:''},{company_name:'B',website:''}]));
    const options = {input, output, noAI: true, limit:1, envFile:path.join(directory,'missing-env')};
    const first = await run(options);
    assert.equal(first.pending, 1);
    const second = await run(options);
    assert.equal(second.pending, 0);
    const third = await run(options);
    assert.equal(third.researched, 2);
    const csv = await fs.readFile(output, 'utf8');
    assert.equal(csv.trim().split('\n').length, 3);
    assert.equal(csv.replace(/^\ufeff/,'').split('\n')[0], 'ceo,company_name,cto,email,website');
  } finally { await fs.rm(directory, {recursive:true,force:true}); }
});

test('preflight rejects reasoning-only empty content and disables NVIDIA thinking', async () => {
  const originalFetch = globalThis.fetch;
  const previousTavily = process.env.TAVILY_API_KEY;
  const previousNvidia = process.env.NVIDIA_API_KEY;
  delete process.env.TAVILY_API_KEY;
  process.env.NVIDIA_API_KEY = 'test-not-a-real-key';
  globalThis.fetch = async (url, options) => {
    const payload = JSON.parse(options.body);
    assert.equal(payload.chat_template_kwargs.enable_thinking, false);
    return new Response(JSON.stringify({choices:[{message:{content:''}}]}), {status:200});
  };
  try { const degraded = await preflight(); assert.match(degraded.llm,/empty content/); }
  finally {
    globalThis.fetch = originalFetch;
    if (previousTavily === undefined) delete process.env.TAVILY_API_KEY; else process.env.TAVILY_API_KEY = previousTavily;
    if (previousNvidia === undefined) delete process.env.NVIDIA_API_KEY; else process.env.NVIDIA_API_KEY = previousNvidia;
  }
});

test('provider authorization failures degrade without repeated requests', async () => {
  const originalFetch = globalThis.fetch;
  const previous = process.env.TAVILY_API_KEY;
  const previousNvidia = process.env.NVIDIA_API_KEY;
  process.env.TAVILY_API_KEY = 'test-not-a-real-key';
  process.env.NVIDIA_API_KEY = 'test-not-a-real-key';
  let calls = 0;
  globalThis.fetch = async () => { calls++; return new Response('{}', {status:401}); };
  try {
    const isolated = await import('../scripts/research-network.mjs?authorization-test');
    const degraded = await isolated.preflight();
    assert.match(degraded.search,/HTTP 401/);
    assert.match(degraded.llm,/HTTP 401/);
    assert.equal(calls,2);
    await isolated.preflight();
    assert.equal(calls,2);
  } finally {
    globalThis.fetch = originalFetch;
    if (previous === undefined) delete process.env.TAVILY_API_KEY; else process.env.TAVILY_API_KEY = previous;
    if (previousNvidia === undefined) delete process.env.NVIDIA_API_KEY; else process.env.NVIDIA_API_KEY = previousNvidia;
  }
});


test('search quota disables once while all known public websites still complete', async () => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(),'partner-quota-test-'));
  const originalFetch = globalThis.fetch;
  const saved = Object.fromEntries(['TAVILY_API_KEY','NVIDIA_API_KEY','OPENAI_API_KEY'].map(k=>[k,process.env[k]]));
  process.env.TAVILY_API_KEY='test-not-a-real-key';
  delete process.env.NVIDIA_API_KEY; delete process.env.OPENAI_API_KEY;
  let searchCalls=0, pageCalls=0;
  globalThis.fetch=async url=>{
    if (url.includes('tavily')) { searchCalls++; return new Response('{}',{status:432}); }
    pageCalls++;
    const response=new Response(`<p>Contact info@${new URL(url).hostname}</p>`,{status:200});
    Object.defineProperty(response,'url',{value:url});
    return response;
  };
  try {
    const input=path.join(directory,'input.json'), output=path.join(directory,'out.csv');
    await fs.writeFile(input,JSON.stringify([{company_name:'A',website:'https://a.example/'},{company_name:'B',website:'https://b.example/'}]));
    const result=await run({input,output,workers:2,envFile:path.join(directory,'missing-env')});
    assert.equal(searchCalls,1); assert.equal(pageCalls,2);
    assert.equal(result.pending,0); assert.equal(result.attempted,2);
    assert.equal(result.field_coverage.email,2);
    assert.match(result.degraded_services.search,/HTTP 432/);
    assert.equal(result.halted_reason,null);
    const evidence=JSON.parse(await fs.readFile(path.join(directory,'out.evidence.json'),'utf8'));
    assert.ok(evidence.results.a.errors.some(e=>e.includes('search unavailable')));
  } finally {
    globalThis.fetch=originalFetch;
    for (const [key,value] of Object.entries(saved)) { if(value===undefined) delete process.env[key]; else process.env[key]=value; }
    await fs.rm(directory,{recursive:true,force:true});
  }
});
