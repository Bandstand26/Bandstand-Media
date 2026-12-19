const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { webcrypto } = require("node:crypto");
const read = relative => fs.readFileSync(path.join(__dirname,"..",relative),"utf8");
const html = read("admin/vendor-leads/index.html");
const shell = html.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
const scripts = ["auth-config.js","inbox.js","affiliates.js"].map(file => read("admin/vendor-leads/"+file)).concat(shell);
const owner = shell.match(/ALLOWED="([^"]+)"/)[1];
const base = "https://bandstandmedia.org/admin/vendor-leads/";
const api = "https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com";
const payload = { partners:[
  {name:"Example partner",code:"BAND_test",active:true,clicks:{ecriture:2,podiumora:1}},
  {name:"Paused partner",code:"BAND_paused",active:false,clicks:{ecriture:0,podiumora:0}},
  {name:"Invited partner",code:"BAND_invited",active:true,inviteStatus:"submitted",clicks:{ecriture:0,podiumora:0}},
  {name:"Pending partner",code:"BAND_pending",active:true,inviteStatus:"sending",clicks:{ecriture:0,podiumora:0}}
],sales:[] };
const submission = {formSource:"vendor_questionnaire", status:"New", vendorKey:"test@example.invalid",answers:{businessName:"Example Vendor",role:"Food",email:"test@example.invalid"}};
const defer = () => { let resolve; const promise=new Promise(r=>resolve=r); return {promise,resolve}; };
const flush = () => new Promise(resolve=>setImmediate(resolve));
class Node {
  constructor(tag, id="") { this.tagName=tag.toUpperCase();this.id=id;this.children=[];this.events={};this.attrs={};this.value="";this.textContent="";this.hidden=false; }
  addEventListener(e, fn){(this.events[e] ||= []).push(fn)}
  dispatch(e){return (this.events[e]||[]).map(fn=>fn({preventDefault(){}}))}
  append(...items){this.children.push(...items)}
  replaceChildren(...items){this.children=items}
  setAttribute(key,value){this.attrs[key]=value}
  removeAttribute(key){delete this.attrs[key]}
  get firstChild(){return this.children[0]}
  get lastChild(){return this.children.at(-1)}
  querySelector(tag){return this.children.find(n=>n.tagName===tag.toUpperCase())}
  reportValidity(){return true}
  showModal(){this.open=true}
  close(){this.open=false}
  focus(){this.focused=true}
  reset(){for(const e of this.elements){e.value="";e.checked=false}}
}
const textOf = node => node.textContent+" "+node.children.map(textOf).join(" ");
const flatten = node => [node,...node.children.flatMap(flatten)];
const response = (data,status=200) => ({ok:status<400,status,json:async()=>data});
function load(url,{storage=new Map(),tokenClaims={email:owner,email_verified:true},affResponse,tokenResponse,inviteResponse}={}){
  const ids = new Map([...html.matchAll(/<([a-z]+)\b([^>]*?)\bid="([^"]+)"([^>]*?)>/g)].map(([,tag,before,id,after])=>{
    const element = new Node(tag,id); element.hidden = /\bhidden\b/.test(before+" "+after); return [id,element];
  }));
  const el = id => ids.get(id);
  el("crm-affiliates").append(new Node("details"));
  for(const id of ["type","role","interest","status"])el(id).value="all";
  el("affiliate-invite-form").elements=[el("affiliate-invite-email")];
  el("affiliate-partner-form").elements=[el("affiliate-name")];
  el("affiliate-sale-form").elements=["affiliate-code","affiliate-product","affiliate-payment","affiliate-confirmed"].map(el);
  const location=new URL(url), historyCalls=[], requests=[], events={}, exports=[];
  const token="fixture."+Buffer.from(JSON.stringify(tokenClaims)).toString("base64url")+".fixture";
  const sessionStorage={setItem(k,v){storage.set(k,v)},getItem:k=>storage.get(k)||null,removeItem:k=>storage.delete(k)};
  const document={getElementById:el,createDocumentFragment:()=>new Node("div"),createElement:t=>{const n=new Node(t);if(t==="a")n.click=()=>exports.push(n.download);return n}};
  const context={URL,URLSearchParams,TextEncoder,Uint8Array,btoa,atob,cache:{},setTimeout:()=>{},Blob,crypto:webcrypto,confirm:()=>true,navigator:{clipboard:{writeText:async()=>{}}},document,location,sessionStorage,
    history:{replaceState(_,__,next){historyCalls.push(next);location.href=next}},
    addEventListener(e,fn){events[e]=fn},
    fetch:async(url,opts)=>{requests.push({url,opts});
      if(url.endsWith("/oauth2/token"))return tokenResponse ? tokenResponse.promise:response({id_token:token});
      assert.equal(opts.headers.Authorization,"Bearer "+token);
      assert.equal(opts.cache,"no-store");
      assert.equal(opts.credentials,"omit");
      if(url===api+"/admin/affiliates" && opts.method==="POST"){
        if (JSON.parse(opts.body).action==="invite") return inviteResponse || response({invited:true},201);
        return response({});
      }
      if(url===api+"/admin/affiliates")return affResponse ? affResponse.promise:response(payload);
      if(url===api+"/admin/vendor-leads?view=submissions")return response({submissions:[submission],programInterestAvailable:true});
      throw Error("unexpected request "+url);
    },
    Option:class extends Node { constructor(text,value){super("option");this.textContent=text;this.value=value}}
  };
  context.window=context;
  vm.createContext(context);
  for(const script of scripts)vm.runInContext(script,context);
  return {el,requests,location,events,historyCalls,storage,exports};
}
const withSignin = () => new Map([["bs_admin_view","affiliates"],["bs_admin_state","fixture-state"],["bs_admin_verifier","fixture-verifier"]]);
(async()=>{
  const signedOut=load(base+"#affiliates");
  assert(signedOut.el("crm-affiliates").hidden&&signedOut.el("workspaceNav").hidden);
  assert.equal(signedOut.requests.length,0);
  signedOut.el("signIn").dispatch("click");
  for(let i=0;i<40&&!signedOut.location.pathname.endsWith("/oauth2/authorize");i++)await new Promise(r=>setTimeout(r,5));
  assert.equal(signedOut.location.pathname,"/oauth2/authorize");
  assert.equal(signedOut.location.searchParams.get("redirect_uri"),base);
  assert.equal(signedOut.storage.get("bs_admin_view"),"affiliates");
  assert.equal(signedOut.requests.length,0);
  const callback=base+"?code=fixture-code&state=fixture-state";
  const instance=load(callback,{storage:withSignin()});
  await flush();
  assert.equal(instance.location.href,base+"#affiliates");
  assert.equal(instance.requests[1].url,api+"/admin/affiliates");
  assert.equal(instance.storage.size,0);
  assert.match(textOf(instance.el("affiliate-output")),/Example partner.*Outbound clicks.*Recorded sales/);
  instance.el("affiliate-name").value="New partner";
  instance.el("affiliate-partner-form").dispatch("submit");await flush();
  assert.deepEqual(JSON.parse(instance.requests[2].opts.body),{action:"partner",name:"New partner"});
  instance.el("affiliate-code").value="BAND_test";instance.el("affiliate-product").value="podiumora";
  instance.el("affiliate-payment").value="pi_fixture123";instance.el("affiliate-confirmed").checked=true;
  instance.el("affiliate-sale-form").dispatch("submit");await flush();
  assert.deepEqual(JSON.parse(instance.requests[4].opts.body),{action:"sale",code:"BAND_test",product:"podiumora",payment:"pi_fixture123",ownerConfirmed:true});
  instance.el("inboxView").dispatch("click");await flush();
  assert(instance.el("crm-affiliates").hidden);
  assert.equal(textOf(instance.el("affiliate-output")).trim(),"");
  assert.match(textOf(instance.el("leads")),/Example Vendor/);
  instance.el("export").dispatch("click");assert.equal(instance.exports[0],"bandstand-filtered-vendor-leads.csv");
  instance.el("search").value="unmatched";instance.el("search").dispatch("input");
  assert.equal(instance.el("export").disabled,true);
  instance.el("affiliatesView").dispatch("click");await flush();
  instance.el("inboxView").dispatch("click");await flush();
  assert.equal(instance.el("search").value,"unmatched");
  assert.equal(instance.el("export").disabled,true);
  instance.el("signOut").dispatch("click");
  assert(instance.el("login").hidden===false&&instance.el("workspaceNav").hidden&&instance.el("dashboard").hidden);
  assert.equal(instance.el("search").value,"");
  assert.equal(textOf(instance.el("leads")).trim(),"");
  assert.equal(instance.location.pathname,"/logout");
  assert.equal(instance.location.searchParams.get("logout_uri"),base);
  const waiting=defer(), beforeHide=load(callback,{affResponse:waiting,storage:withSignin()});
  await flush();
  beforeHide.el("affiliate-name").value="unsaved private details";
  beforeHide.events.pagehide();
  waiting.resolve(response(payload));await flush();
  assert.equal(beforeHide.el("affiliate-name").value,"");
  assert(beforeHide.el("workspaceNav").hidden&&beforeHide.el("crm-affiliates").hidden);
  assert.equal(textOf(beforeHide.el("affiliate-output")).trim(),"");
  const pendingToken=defer(), leaving=load(callback,{tokenResponse:pendingToken,storage:withSignin()});
  leaving.events.pagehide();
  pendingToken.resolve(response({id_token:"fixture."+Buffer.from(JSON.stringify({email:owner,email_verified:true})).toString("base64url")+".fixture"}));await flush();
  assert(leaving.el("workspaceNav").hidden);
  assert.equal(leaving.requests.length,1);
  const denied=load(callback,{storage:withSignin(),tokenClaims:{email:"outside@example.invalid",email_verified:true}});
  await flush();assert.equal(denied.requests.length,1);assert(denied.el("workspaceNav").hidden);
  const inviteCount = view => view.requests.filter(r=>r.opts.method==="POST" && r.url===api+"/admin/affiliates" && JSON.parse(r.opts.body).action==="invite");
  const openInvite = view => {
    const matches=flatten(view.el("affiliate-output")).filter(n=>n.tagName==="BUTTON"&&n.textContent==="Invite affiliate");
    assert.equal(matches.length,1,"Only the active partner without an existing invite is offered an invite.");
    matches[0].dispatch("click");
    assert(view.el("affiliate-invite-dialog").open);
    assert.equal(view.el("affiliate-invite-partner").textContent,"Example partner");
    return matches[0];
  };
  const reviewInvite = (view,address) => {
    view.el("affiliate-invite-email").value=address;
    view.el("affiliate-invite-form").dispatch("submit");
    assert(!view.el("affiliate-invite-review").hidden);
  };
  const canInvite=load(callback,{storage:withSignin()});await flush();
  openInvite(canInvite);
  canInvite.el("affiliate-invite-send").dispatch("click");await flush();
  assert.equal(inviteCount(canInvite).length,0,"Opening a dialog cannot send.");
  reviewInvite(canInvite,"wrong@example.invalid");
  canInvite.el("affiliate-invite-dialog").dispatch("cancel");await flush();
  assert.equal(inviteCount(canInvite).length,0,"Cancel after review cannot send.");
  assert.equal(canInvite.el("affiliate-invite-email").value,"");
  const trigger=openInvite(canInvite);reviewInvite(canInvite," Affiliate@Example.INVALID ");
  assert.equal(canInvite.el("affiliate-invite-recipient").textContent,"affiliate@example.invalid");
  assert.equal(inviteCount(canInvite).length,0,"Review alone cannot send.");
  canInvite.el("affiliate-invite-send").dispatch("click");
  canInvite.el("affiliate-invite-send").dispatch("click");await flush();
  assert.equal(inviteCount(canInvite).length,1,"Double-submit cannot send twice.");
  assert.deepEqual(JSON.parse(inviteCount(canInvite)[0].opts.body),{action:"invite",code:"BAND_test",email:"affiliate@example.invalid",ownerConfirmed:true});
  assert.equal(canInvite.el("affiliate-invite-dialog").open,false);
  assert.equal(canInvite.el("affiliate-invite-email").value,"");
  assert.equal(canInvite.el("affiliate-invite-recipient").textContent,"");
  assert.equal(canInvite.storage.size,0);
  assert(trigger.disabled);assert.match(canInvite.el("affiliate-status").textContent,/submitted.*affiliate@/);
  canInvite.el("signOut").dispatch("click");
  assert.equal(canInvite.el("affiliate-status").textContent,"");
  for (const [status,code,expect] of [[409,"already_invited",/already linked/],[409,"partner_inactive",/paused/],[409,"invite_already_started",/pending/],[503,"",/couldn’t confirm/]]) {
    const failed=load(callback,{storage:withSignin(),inviteResponse:response({code},status)});await flush();
    openInvite(failed);reviewInvite(failed,"recipient@example.invalid");
    failed.el("affiliate-invite-send").dispatch("click");await flush();
    assert.match(failed.el("affiliate-invite-status").textContent,expect);
    failed.el("affiliate-invite-send").dispatch("click");await flush();
    assert.equal(inviteCount(failed).length,1);
  }
  const inviteWait=defer(), hide=load(callback,{storage:withSignin(),inviteResponse:inviteWait.promise});await flush();
  openInvite(hide);reviewInvite(hide,"private@example.invalid");
  hide.el("affiliate-invite-send").dispatch("click");
  hide.el("affiliate-invite-cancel").dispatch("click");
  assert(hide.el("affiliate-invite-dialog").open,"The send is already in flight.");
  hide.events.pagehide();
  inviteWait.resolve(response({invited:true},201));await flush();
  assert.equal(hide.el("affiliate-invite-dialog").open,false);
  assert.equal(hide.el("affiliate-invite-email").value,"");
  assert.equal(hide.el("affiliate-invite-recipient").textContent,"");
  assert.equal(hide.el("affiliate-status").textContent,"");
  console.log("BandStand owner sign-in, deliberate affiliate invitations, inbox filters/export, and sign-out/pagehide checks passed.");
})().catch(error=>{console.error(error);process.exitCode=1});
