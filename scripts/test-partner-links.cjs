const fs=require("node:fs");
const path=require("node:path");
const html=fs.readFileSync(path.join(__dirname,"..","partners.html"),"utf8");
const code=fs.readFileSync(path.join(__dirname,"..","partner-links.js"),"utf8");
const assert=require("node:assert/strict");
const rawLinks=[...html.matchAll(/data-partner-destination="([^"]+)" href="([^"]+)"/g)].map(m=>[m[1],m[2]]);
function run(search,fail=false){
const requests=[]; const links=rawLinks.map(([product,href])=>({href,dataset:{partnerDestination:product},events:{},addEventListener(event,fn){this.events[event]=fn}}));
const doc={querySelectorAll:selector=>selector==="a[data-partner-destination]"?links:[]};const fetch=(url,options)=>{requests.push({url,options});return fail?Promise.reject(new Error("offline")):Promise.resolve()};
new Function("window","document","fetch",code)({location:{search}},doc,fetch);
return {requests,links};
}
const out=run("?junk=ignored&ref=BAND_Test-86",true);
assert.equal(out.links.length,2,"two destinations");
assert.equal(out.links[0].href,"https://getecriture.com/?ref=BAND_Test-86#pricing","Écriture target preserved");
assert.equal(out.links[1].href,"https://lepodium.site/account?mode=signup&ref=BAND_Test-86","Podiumora signup mode preserved");
assert.equal(out.requests.length,0,"no on-load requests");
out.links[0].events.click();
out.links[1].events.auxclick({button:2});
assert.equal(out.requests.length,1,"right click doesn't count");
out.links[1].events.auxclick({button:1});
assert.equal(out.requests.length,2,"middle click counts");
for(let i=0;i<out.requests.length;i++){
 const {url,options}=out.requests[i];
 assert.equal(url,"https://6pnfk4d1eb.execute-api.us-east-2.amazonaws.com/affiliate-click","fixed API");
 assert(options.mode==="no-cors"&&options.keepalive&&options.credentials==="omit"&&options.headers["Content-Type"]==="text/plain","best effort, credential-free");
 assert.equal(options.body,JSON.stringify({code:"BAND_Test-86",product:rawLinks[i][0]}),"only accepted code and product");
}
for(const search of ["","?ref=","?ref=A&ref=B","?ref=one%0A","?ref=%3Cscript%3E","?ref="+ "A".repeat(65),"?ref=https%3A%2F%2Fother.example","?unrelated=1"]){
const {links,requests}=run(search);assert(links.every((link,i)=>link.href===rawLinks[i][1]&&!link.events.click)&&requests.length===0,"defaults intact "+search);
}
assert(html.includes('content="noindex, follow"'),"no indexing");
console.log("Passed page wiring: two destinations, preserved signup query/anchor, click-only counters, blocked malformed/duplicate/missing ref inputs, failure nonblocking, noindex.");
