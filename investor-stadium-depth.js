(() => {
 const hero=document.querySelector('.hero');
 if(!hero||!window.matchMedia)return;
 const active=window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 1121px) and (prefers-reduced-motion: no-preference)');
 let x=0,y=0,frame=0;
 function draw(){
   frame=0;
   hero.style.setProperty('--drift-x',(-x*12).toFixed(2)+'px');
   hero.style.setProperty('--drift-y',(-y*8).toFixed(2)+'px');
   hero.style.setProperty('--lift-x',(x*10).toFixed(2)+'px');
   hero.style.setProperty('--lift-y',(y*7).toFixed(2)+'px');
 }
 function reset(){x=0;y=0;if(frame)cancelAnimationFrame(frame);draw();}
 hero.addEventListener('pointermove',e=>{
   if(!active.matches||e.pointerType!=='mouse')return;
   const r=hero.getBoundingClientRect();if(!r.width||!r.height)return;
   x=Math.max(-1,Math.min(1,2*(e.clientX-r.left)/r.width-1));
   y=Math.max(-1,Math.min(1,2*(e.clientY-r.top)/r.height-1));
   if(!frame)frame=requestAnimationFrame(draw);
 },{passive:true});
 hero.addEventListener('pointerleave',reset,{passive:true});
 active.addEventListener('change',reset);
})();
