const {test}=require("node:test"), assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"), {runInNewContext}=require("node:vm");
const path=require("node:path");
const src=readFileSync(path.join(__dirname,"..","district-quote.js"),"utf8");
function boot(search, response=[]) {
  const status={textContent:""}, product={value:""}, btn={disabled:false};
  const requests=[], values={districtName:"Example Schools", contactName:"Example Contact", email:"buyer@example.org", region:"Louisiana", consent:"yes"};
  const link={href:"https://bandstandmedia.org/partners.html?quote=ecriture#district-quote"};
  const form={hidden:true, resets:0, addEventListener(_,fn){this.submit=fn}, querySelector(){return btn},
    reportValidity(){return true}, reset(){this.resets++}, elements:{namedItem(){return product}}};
  let uuid=0;
  runInNewContext(src,{
    document:{getElementById(id){return id.endsWith("form")?form:status},querySelectorAll(){return [link]}},
    location:{search},URL,URLSearchParams,AbortController,setTimeout,clearTimeout,
    crypto:{randomUUID(){return "mock-id-"+ ++uuid}},
    FormData:class {get(key){return key==="product"?product.value:values[key]}},
    async fetch(url,opts){requests.push([url,JSON.parse(opts.body)]);
      const [status,json]=response.shift(); return {ok:status===200,status,json:async()=>json};
    }
  });
  return {product,form,status,link,requests,btn};
}
test("each direct link preselects its product; referral stays on internal quote link",()=>{
  for (const [query,product] of [["ecriture","Écriture"],["podiumora","Podiumora"]]) {
    const p=boot("?quote="+query+"&ref=verified-format");
    assert.equal(p.product.value,product);
    assert.equal(new URL(p.link.href).searchParams.get("ref"),"verified-format");
    assert.equal(p.form.hidden,false);
  }
  assert.equal(boot("?quote=ecriture&quote=podiumora").product.value,"");
});
test("no success on unrelated response; retry uses same ID and confirms only the quote",async()=>{
  const p=boot("?quote=podiumora&ref=partner123",[[200,{message:"Generic signup"}],[200,{accepted:"district_quote_v1"}]]);
  const event={preventDefault(){}};
  await p.form.submit(event);
  assert.match(p.status.textContent,/couldn't confirm/);
  assert.equal(p.form.resets,0);
  await p.form.submit(event);
  assert.match(p.status.textContent,/received your district quote/);
  assert.equal(p.form.resets,1);
  assert.equal(p.requests[0][1].requestId,p.requests[1][1].requestId);
  assert.equal(p.requests[1][1].answers.referralCode,"partner123");
  assert.equal(p.requests[1][1].answers.product,"Podiumora");
});
