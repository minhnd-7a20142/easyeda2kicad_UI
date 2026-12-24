const $=id=>document.getElementById(id);
const data=await (await fetch('review/'+new URLSearchParams(location.search).get('id'))).json();
$('name').textContent=data.source+' · '+data.title;
$('warn').textContent=data.warnings.join(' • ')||'Đã đối chiếu số chân với pad. Kiểm tra cực tính và cơ khí trước khi sử dụng.';
$('matches').textContent='Cùng bố trí pad trong PcbLib đích: '+(data.same.join(', ')||'—');
$('pads').textContent='Pin: '+data.pins.join('  |  ')+'\nPad · X,Y · W × H · mm\n'+data.pads.join('\n');
function save(url,file){const a=document.createElement('a');a.href=url;a.download=file;a.click()}
for(const [key,id] of [['symbol','sym'],['footprint','fp']]){
 const img=$(id);img.src='data:image/svg+xml;base64,'+data[key];img.onclick=()=>img.classList.toggle('big');
 $(key).onclick=()=>save(img.src,key+'.svg');
}
$('print').onclick=()=>window.print();
$('png').onclick=()=>{let c=document.createElement('canvas');c.width=2000;c.height=1400;let ctx=c.getContext('2d');ctx.fillStyle='#101821';ctx.fillRect(0,0,c.width,c.height);
const img=$('fp'),vb=new DOMParser().parseFromString(atob(data.footprint),'image/svg+xml').documentElement.viewBox.baseVal;
let scale=Math.min(c.width/vb.width,c.height/vb.height);ctx.drawImage(img,0,0,vb.width*scale,vb.height*scale);save(c.toDataURL(),'footprint.png')};
let size,view;
$('delta').onclick=()=>{$('error').textContent=size?size.map((v,i)=>{let el=$('xyz'[i]);return el.value?(v-el.valueAsNumber).toFixed(3):'—'}).join(' / ')+' mm':'Hãy mở STEP 3D'};
$('show').disabled=!data.models.length;
$('show').onclick=async()=>{
 const el=$('model');el.hidden=!el.hidden;document.querySelector('main').hidden=!el.hidden;
 document.querySelector('main').style.display=el.hidden?'grid':'none';
 $('show').textContent=el.hidden?'STEP 3D':'2D';
 if(view||el.hidden)return;
 try{const {showModel}=await import('./preview3d/viewer.js');
 view=await showModel(el,{models:data.models},new AbortController().signal,{
 onBounds:(v,min,max)=>{size=v;$('extent').textContent='Bao lưới STEP XYZ ≈ '+v.map(x=>x.toFixed(3)).join(' × ')+' mm · Zmin '+min[2].toFixed(3)+(data.center?' · Gợi ý dịch XYZ về tâm dãy pad và Z=0 (mm): '+[...data.center.map((c,i)=>c-(min[i]+max[i])/2),-min[2]].map(x=>x.toFixed(3)).join(' / '):'')+' · Shift + nhấp hai điểm để đo'},
 onMeasure:s=>$('measurement').textContent=s});}
 catch(e){$('extent').textContent=e.message}
};
