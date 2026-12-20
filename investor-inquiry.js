(() => {
 const form=document.querySelector('#overview-form'), status=document.querySelector('#overview-status');
 if(!form||!status||!window.fetch)return;
 const button=form.querySelector('button[type="submit"]');
 let pending=false;
 form.addEventListener('submit',async event=>{
  event.preventDefault();
  if(pending||!form.reportValidity())return;
  const payload=Object.fromEntries(new FormData(form));
  pending=true;button.disabled=true;status.textContent='Sending your request…';
  const controller=new AbortController();
  const timeout=setTimeout(()=>controller.abort(),12000);
  try{
   const res=await fetch(form.action,{method:'POST',credentials:'omit',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:controller.signal});
   const result=await res.json().catch(()=>({}));
   if(res.status!==201||result.ok!==true)throw Error(result.error||'We couldn’t confirm your request. Try again or use the email link.');
   form.reset();status.textContent='Request received. BandStand Media can follow up at the email you provided.';
  }catch(error){
   status.textContent=error.name==='AbortError'||error instanceof TypeError?'We couldn’t confirm your request. Try again or use the email link.':error.message;
  }finally{clearTimeout(timeout);pending=false;button.disabled=false;}
 });
 form.hidden=false;
})();
