const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {webcrypto} = require("node:crypto");
const read = name => fs.readFileSync(path.join(__dirname,"..",name),"utf8");
const html=read("affiliate-dashboard.html"), source=read("affiliate-dashboard.js");
const domain="https://bandstand-affiliates-950725739970.auth.us-east-2.amazoncognito.com";
const callback="https://bandstandmedia.org/affiliate-dashboard.html";
const api="https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com";
const key="bs_affiliate_pkce", config={domain,clientId:"fixtureclient1"};
const privateReport={
  partner:{name:"Example Affiliate",code:"GOLD-Test_123",email:"private@example.invalid"},
  totals:{ecriture:{sales:1,paid:1,unpaid:0},podiumora:{sales:1,paid:0,unpaid:1}},
  sales:[
    {product:"ecriture",recordedAt:"2026-12-19T12:00:00Z",payoutAt:"2026-12-20T12:00:00Z",payment:"pi_DO_NOT_RENDER"},
    {product:"podiumora",recordedAt:"2026-12-20T12:00:00Z",payoutAt:null}
  ],
  nextCursor:null
};
class Element {
  constructor(){this.children=[];this.events={};this.textContent="";this.value="";this.hidden=false}
  addEventListener(name,handler){this.events[name]=handler}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  focus(){this.focused=true}
  select(){this.selected=true}
}
const content = n => n.textContent+" "+n.children.map(content).join(" ");
const tick = () => new Promise(resolve=>setImmediate(resolve));
const res = (body,status=200) => ({ok:status<400,status,json:async()=>body});
function load(url,{store=new Map(),cfg=res(config),report=res(privateReport),token=res({id_token:"aaa.bbb.ccc"})}={}){
  const nodes=Object.fromEntries([...html.matchAll(/id="portal-([a-z]+)"([^>]*)/g)].map(([,id,attrs])=>{
    const node=new Element();node.hidden=/\bhidden\b/.test(attrs);return [id,node];
  }));
  const current=new URL(url), calls=[], events={}, clipboard=[];
  const location={get search(){return current.search},assign(target){current.href=target}};
  const ctx={
    URL,URLSearchParams,TextEncoder,Uint8Array,btoa,crypto:webcrypto,location,
    document:{getElementById:id=>nodes[id.replace("portal-","")],createElement:()=>new Element()},
    history:{replaceState(_s,_t,url){current.href=url}},
    addEventListener:(event,handler)=>{events[event]=handler},
    navigator:{clipboard:{writeText:async value=>clipboard.push(value)}},
    sessionStorage:{getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},
    fetch:async(url,opts)=>{
      calls.push({url,opts});
      if(url===api+"/affiliate-portal-config")return cfg;
      if(url===domain+"/oauth2/token")return token;
      if(url===api+"/affiliate/me")return report;
      throw new Error("Unexpected call: "+url)
    }
  };
  vm.runInNewContext(source,ctx);
  return {nodes,calls,events,clipboard,current,store};
}
(async()=>{
  const home=load(callback);
  await tick();
  assert(!home.nodes.signin.hidden&&home.nodes.report.hidden);
  assert.deepEqual(home.calls.map(x=>x.url),[api+"/affiliate-portal-config"]);
  home.nodes.signin.events.click();
  for(let i=0;i<50&&home.current.origin!==domain;i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(home.current.origin,domain);
  assert.equal(home.current.pathname,"/oauth2/authorize");
  assert.equal(home.current.searchParams.get("code_challenge_method"),"S256");
  assert.equal(home.current.searchParams.get("redirect_uri"),callback);
  const original=new Map(home.store);
  assert.deepEqual([...original.keys()],[key]);
  const pending=JSON.parse(original.get(key));
  assert.equal(home.current.searchParams.get("state"),pending.state);
  assert.notEqual(home.current.searchParams.get("code_challenge"),pending.verifier);
  const auth=callback+"?code=sample&state="+pending.state;
  const user=load(auth,{store:new Map(original)});
  await tick();
  assert.equal(user.current.href,callback);
  assert.equal(user.store.size,0);
  assert.deepEqual(user.calls.map(x=>x.url),[api+"/affiliate-portal-config",domain+"/oauth2/token",api+"/affiliate/me"]);
  assert.equal(user.calls[1].opts.body.get("code_verifier"),pending.verifier);
  assert.equal(user.calls[2].opts.headers.Authorization,"Bearer aaa.bbb.ccc");
  assert.equal(user.calls[2].opts.cache,"no-store");
  assert(!user.nodes.report.hidden&&user.nodes.login.hidden);
  assert.equal(user.nodes.name.textContent,"Example Affiliate");
  assert.equal(user.nodes.link.value,"https://bandstandmedia.org/partners.html?ref=GOLD-Test_123");
  assert.match(content(user.nodes.totals),/Écriture.*Confirmed sales\s+1.*Payout recorded\s+1.*Podiumora/);
  assert.match(content(user.nodes.sales),/Payout recorded:.*Payout not recorded/);
  assert.doesNotMatch(content(user.nodes.sales),/DO_NOT_RENDER|private@example/);
  await user.nodes.copy.events.click();
  assert.deepEqual(user.clipboard,["https://bandstandmedia.org/partners.html?ref=GOLD-Test_123"]);
  user.nodes.signout.events.click();
  assert.equal(user.current.origin,domain);
  assert.equal(user.current.pathname,"/logout");
  assert.equal(user.current.searchParams.get("logout_uri"),callback);
  assert(user.nodes.report.hidden&&!user.nodes.login.hidden);
  assert.equal(user.nodes.link.value,"");
  assert.equal(user.nodes.sales.children.length,0);
  const bad=load(callback+"?code=sample&state=wrong",{store:new Map(original)});
  await tick();assert.equal(bad.calls.length,1);assert(bad.nodes.report.hidden);
  const unlinked=load(auth,{store:new Map(original),report:res({},403)});
  await tick();assert(unlinked.nodes.report.hidden);assert.match(unlinked.nodes.status.textContent,/isn’t linked/);
  const down=load(callback,{cfg:res({},404)});
  await tick();assert(down.nodes.signin.hidden);assert.match(down.nodes.status.textContent,/unavailable/);
  const otherDomain=load(callback,{cfg:res({domain:"https://other.invalid",clientId:"fixture"})});
  await tick();assert(otherDomain.nodes.signin.hidden);assert.equal(otherDomain.calls.length,1);
  let finish;
  const leaving=load(auth,{store:new Map(original),report:new Promise(r=>finish=r)});
  await tick();
  leaving.events.pagehide();
  finish(res(privateReport));await tick();
  assert(leaving.nodes.report.hidden);assert.equal(leaving.nodes.sales.children.length,0);
  console.log("Affiliate dashboard: invite-only entry, checked auth callback, partner-only report, privacy, and sign-out tests passed.");
})().catch(error=>{console.error(error);process.exitCode=1});
