let THREE, OrbitControls, TransformControls, GLTFLoader, gltf;

const $ = (id) => document.getElementById(id);
const state = {role:null, products:[],projects:[],current:null,items:[],selected:null,scene:null,camera:null,renderer:null,orbit:null,transform:null,roomGroup:null,itemsGroup:null,objects:new Map(),renderToken:0};
const safe = (s) => String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const money = (n) => Number(n).toLocaleString('fr-DZ')+' DZD';
const button = (id,fn) => $(id).addEventListener('click',fn);
function notify(message,error=false){const el=$('toast');el.textContent=message;el.classList.remove('hidden');el.classList.toggle('error',error);clearTimeout(notify.timer);notify.timer=setTimeout(()=>el.classList.add('hidden'),5000)}
async function api(path,opts={}){let response;try{response=await fetch('/api'+path,opts)}catch(e){throw new Error('Cannot reach the Ardoka server: '+e.message)}let payload=await response.json().catch(()=>({detail:'Invalid response'}));if(!response.ok)throw new Error(typeof payload.detail==='string'?payload.detail:JSON.stringify(payload.detail));return payload}
async function json(path,body,method='POST'){return api(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
async function upload(file){if(!file)throw new Error('Choose an image file first');const form=new FormData();form.append('file',file);return (await api('/uploads',{method:'POST',body:form})).path}
function setRole(role){state.role=role;$('role-gate').classList.add('hidden');$('client').classList.toggle('hidden',role!=='client');$('seller').classList.toggle('hidden',role!=='seller');if(role==='client')refreshProjects();if(role==='seller')renderSeller()}
button('choose-client',()=>setRole('client'));button('choose-seller',()=>{location.href='/marketplace?role=seller'});button('role-switch',()=>{state.role=null;$('client').classList.add('hidden');$('seller').classList.add('hidden');$('role-gate').classList.remove('hidden')});
button('new-project-toggle',()=>{$('new-project-form').classList.toggle('hidden')});

async function refreshProducts(){state.products=await api('/products');renderSeller();renderCatalog()}
async function refreshProjects(){state.projects=await api('/projects');$('project-count').textContent=state.projects.length;$('project-list').innerHTML=state.projects.map(p=>`<button class="project-row ${p.id===state.current?.id?'active':''}" data-project="${p.id}"><img src="${safe(p.image_path)}" alt="Room"><span><strong>${safe(p.name)}</strong><small>${p.width}m × ${p.depth}m · ${p.scene.length} items</small></span></button>`).join('')||'<p class="hint">No rooms yet. Upload your first room photo.</p>';document.querySelectorAll('[data-project]').forEach(el=>el.addEventListener('click',()=>openProject(el.dataset.project)))}
button('create-room',async()=>{const b=$('create-room');b.disabled=true;try{const initial=$('initial-budget').value.trim();if(initial&&(!Number.isSafeInteger(Number(initial))||Number(initial)<1||Number(initial)>100000000))throw Error('Enter a valid whole DZD budget.');const path=await upload($('room-file').files[0]);const p=await json('/projects',{name:$('room-name').value.trim(),prompt:$('room-prompt').value.trim(),image_path:path,width:Number($('room-width').value),depth:Number($('room-depth').value),height:Number($('room-height').value)});notify('Room created.');await refreshProjects();await openProject(p.id);if(state.current?.id===p.id){$('design-budget').value=$('initial-budget').value;$('design-engine').value=$('initial-engine').value;$('design-previews').checked=$('initial-previews').checked;if($('auto-empty').checked&&confirm('Generate a paid WaveSpeed empty-room reference?'))await startJob('empty_room',p.id,null,$('empty-room'));if($('auto-design').checked)await generateDesign()}}catch(e){notify(e.message,true)}finally{b.disabled=false}});
button('create-product',async()=>{const b=$('create-product');b.disabled=true;try{const path=await upload($('product-file').files[0]);await json('/products',{image_path:path,name:$('product-name').value.trim(),seller:$('seller-name').value.trim(),description:$('product-description').value.trim(),style:$('product-style').value.trim(),price_dzd:Number($('product-price').value),width:Number($('product-width').value),depth:Number($('product-depth').value),height:Number($('product-height').value)});notify('Product added to your local SQLite catalog.');$('product-file').value='';$('product-name').value='';await refreshProducts()}catch(e){notify(e.message,true)}finally{b.disabled=false}});
function renderSeller(){const container=$('seller-products');if(!container)return;$('seller-count').textContent=state.products.length;container.innerHTML=state.products.map(p=>`<article class="product-card"><img src="${safe(p.image_path)}" alt="${safe(p.name)}"><h3>${safe(p.name)}</h3><p>${safe(p.seller)} · ${p.width}×${p.depth}×${p.height} m</p><div class="price">${money(p.price_dzd)}</div><p>3D asset: ${safe(p.status)}</p><button class="btn ${p.model_path?'btn-outline':'btn-dark'}" data-generate="${p.id}">${p.model_path?'Regenerate 3D model':'Generate 3D with WaveSpeed'}</button></article>`).join('')||'<p class="muted">No products yet. Add your first piece of furniture.</p>';document.querySelectorAll('[data-generate]').forEach(el=>el.addEventListener('click',()=>startJob('furniture_3d',null,el.dataset.generate,el)))}
function renderCatalog(){const list=$('recommendation-list');if(!list)return;$('catalog-count').textContent=state.products.length;list.innerHTML=state.products.map(p=>`<div class="catalog-item"><img src="${safe(p.image_path)}" alt=""><div class="grow"><strong>${safe(p.name)}</strong><small>${money(p.price_dzd)} · ${safe(p.model_path?'GLB':'preview')}</small></div><button class="btn btn-outline" data-add="${p.id}">+ Add</button></div>`).join('')||'<p class="hint">Add products in Seller Studio, then return here.</p>';document.querySelectorAll('[data-add]').forEach(el=>el.addEventListener('click',()=>addFurniture(el.dataset.add)))}

async function openProject(id){try{state.current=await api('/projects/'+id);state.items=state.current.scene.map(x=>({...x}));state.selected=null;clearReplacements();$('editor-empty').classList.add('hidden');$('editor-active').classList.remove('hidden');$('active-room-name').textContent=state.current.name;$('room-meta').textContent=`${state.current.width} × ${state.current.depth} × ${state.current.height} m`;$('reference-image').src=state.current.image_path;setEmptyPreview();await refreshProjects();if(!state.renderer)await initViewer();buildRoom();await rebuildFurniture();renderPlaced()}catch(e){notify(e.message,true)}}
function setEmptyPreview(){const p=state.current;const el=$('empty-preview');el.style.backgroundImage=p.empty_image_path?`url("${p.empty_image_path.replaceAll('"','%22')}")`:'';el.textContent=p.empty_image_path?'':'Not generated'}
button('save-scene',async()=>{if(!state.current)return;try{state.current=await json('/projects/'+state.current.id+'/scene',{items:state.items},'PUT');notify('Design saved to SQLite.');await refreshProjects()}catch(e){notify('Unable to save: '+e.message,true)}});
button('empty-room',async()=>{if(state.current)await startJob('empty_room',state.current.id,null,$('empty-room'))});
button('edit-dims',async()=>{if(!state.current)return;const p=state.current;const w=prompt('Room width in meters (measured if possible)',String(p.width));if(w===null)return;const d=prompt('Room depth in meters',String(p.depth));if(d===null)return;const h=prompt('Room height in meters',String(p.height));if(h===null)return;try{state.current=await json('/projects/'+p.id+'/room',{width:Number(w),depth:Number(d),height:Number(h)},'PUT');$('room-meta').textContent=`${w} × ${d} × ${h} m`;buildRoom();notify('Room dimensions changed. Review furniture positions before saving.')}catch(e){notify(e.message,true)}});
async function startJob(kind,project_id,product_id,el){el.disabled=true;try{const existing=kind==='empty_room'?state.current?.empty_image_path:state.products.find(x=>x.id===product_id)?.model_path;const force=Boolean(existing);if(force&&!confirm('Regenerate this existing asset? This may consume additional credits.'))return;const job=await json('/jobs',{kind,project_id,product_id,force});notify('WaveSpeedAI job submitted. It may take several minutes; paid inference is enabled.');pollJob(job.id,kind,project_id,product_id)}catch(e){notify(e.message,true)}finally{el.disabled=false}}
async function pollJob(id,kind,project_id,product_id){let ticks=0;const timer=setInterval(async()=>{try{const j=await api('/jobs/'+id);if(j.status==='completed'){clearInterval(timer);notify(kind==='empty_room'?'AI empty-room image ready.':'Furniture 3D asset generated; review geometry before relying on it.');if(kind==='empty_room'&&state.current?.id===project_id){state.current=await api('/projects/'+project_id);setEmptyPreview()}await refreshProducts();if(kind==='furniture_3d'&&state.current)await rebuildFurniture();return}if(['failed','needs_recheck','cancelled','timeout'].includes(j.status)){clearInterval(timer);notify(`WaveSpeed job: ${j.status}. ${j.error||''}`,true)}if(++ticks>200){clearInterval(timer);notify('Job still running. You can check /api/jobs later.')}}catch(e){clearInterval(timer);notify('Job status: '+e.message,true)}},3200)}

async function initViewer(){
const modules=await Promise.all([import('three'),import('three/addons/controls/OrbitControls.js'),import('three/addons/controls/TransformControls.js'),import('three/addons/loaders/GLTFLoader.js')]);
THREE=modules[0]; OrbitControls=modules[1].OrbitControls; TransformControls=modules[2].TransformControls; GLTFLoader=modules[3].GLTFLoader; gltf=new GLTFLoader();
const host=$('scene-canvas');const scene=new THREE.Scene();scene.background=new THREE.Color('#e7ece7');const camera=new THREE.PerspectiveCamera(50,1,.07,130);camera.position.set(7,6,8);const renderer=new THREE.WebGLRenderer({antialias:true,alpha:false});renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;host.appendChild(renderer.domElement);scene.add(new THREE.HemisphereLight(0xffffff,0xa2b3a6,2));const sunlight=new THREE.DirectionalLight(0xffffff,2);sunlight.position.set(-4,9,5);sunlight.castShadow=true;sunlight.shadow.mapSize.set(1024,1024);sunlight.shadow.camera.left=-14;sunlight.shadow.camera.right=14;sunlight.shadow.camera.top=14;sunlight.shadow.camera.bottom=-14;scene.add(sunlight);
const orbit=new OrbitControls(camera,renderer.domElement);orbit.target.set(0,1,0);orbit.enableDamping=true;orbit.maxPolarAngle=Math.PI*.51;orbit.update();const transform=new TransformControls(camera,renderer.domElement);transform.addEventListener('dragging-changed',event=>orbit.enabled=!event.value);transform.addEventListener('objectChange',()=>{if(!state.selected)return;const entry=state.objects.get(state.selected);const item=state.items.find(i=>i.id===state.selected);if(entry&&item){item.x=Number(entry.position.x.toFixed(3));item.z=Number(entry.position.z.toFixed(3));item.rotation=Number(entry.rotation.y.toFixed(3));entry.position.y=0;renderPlaced()}});scene.add(transform.getHelper());const roomGroup=new THREE.Group();const itemsGroup=new THREE.Group();scene.add(roomGroup,itemsGroup);Object.assign(state,{scene,camera,renderer,orbit,transform,roomGroup,itemsGroup});const observer=new ResizeObserver(()=>{const width=Math.max(host.clientWidth,1),height=Math.max(host.clientHeight,1);renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix()});observer.observe(host);
const ray=new THREE.Raycaster(),mouse=new THREE.Vector2();let down=null;renderer.domElement.addEventListener('pointerdown',e=>{down={x:e.clientX,y:e.clientY}});renderer.domElement.addEventListener('pointerup',e=>{if(!down||Math.hypot(e.clientX-down.x,e.clientY-down.y)>6)return;const rect=renderer.domElement.getBoundingClientRect();mouse.set(((e.clientX-rect.left)/rect.width)*2-1,-((e.clientY-rect.top)/rect.height)*2+1);ray.setFromCamera(mouse,camera);for(const hit of ray.intersectObjects(itemsGroup.children,true)){let obj=hit.object;while(obj&&!obj.userData.itemId)obj=obj.parent;if(obj){selectItem(obj.userData.itemId);return}}});function animate(){requestAnimationFrame(animate);orbit.update();renderer.render(scene,camera)}animate()}
function buildRoom(){if(!state.scene||!state.current)return;const group=state.roomGroup;while(group.children.length){const obj=group.children[0];group.remove(obj);obj.traverse(n=>{if(n.geometry)n.geometry.dispose();if(n.material){const m=Array.isArray(n.material)?n.material:[n.material];m.forEach(x=>x.dispose())}})}const {width:w,depth:d,height:h}=state.current;const floor=new THREE.Mesh(new THREE.BoxGeometry(w,.11,d),new THREE.MeshStandardMaterial({color:'#d4c6ae',roughness:.93}));floor.position.y=-.06;floor.receiveShadow=true;group.add(floor);const wallMaterial=new THREE.MeshStandardMaterial({color:'#f9f9f5',roughness:1,transparent:true,opacity:.87,side:THREE.DoubleSide});function wall(x,y,z,wid,hei,dep){const m=new THREE.Mesh(new THREE.BoxGeometry(wid,hei,dep),wallMaterial);m.position.set(x,y,z);m.receiveShadow=true;group.add(m)}wall(0,h/2,-d/2,w,h,.05);wall(-w/2,h/2,0,.05,h,d);wall(w/2,h/2,0,.05,h,d);const grid=new THREE.GridHelper(Math.max(w,d)+.05,Math.max(6,Math.round(Math.max(w,d)*2)),0xb5bcb3,0xd4d9d0);grid.position.y=.005;group.add(grid);state.orbit.maxDistance=Math.max(w,d)*4;state.camera.position.set(w*1.65,h*1.8,d*1.5);state.orbit.target.set(0,h*.35,0);state.orbit.update()}
function cleanObjects(){state.transform.detach();state.selected=null;for(const entry of state.objects.values())state.itemsGroup.remove(entry);state.objects.clear()}
function placeholder(p){const geo=new THREE.BoxGeometry(p.width,p.height,p.depth);const mat=new THREE.MeshStandardMaterial({color:0x829f8f,roughness:.85});const box=new THREE.Mesh(geo,mat);box.position.y=p.height/2;box.castShadow=true;box.receiveShadow=true;return box}
async function buildInstance(item,token){const p=state.products.find(x=>x.id===item.product_id);if(!p)return;const group=new THREE.Group();group.userData.itemId=item.id;group.position.set(item.x,0,item.z);group.rotation.y=item.rotation;group.add(placeholder(p));state.itemsGroup.add(group);state.objects.set(item.id,group);if(p.model_path&&p.model_path.startsWith('https://')){try{const result=await gltf.loadAsync(p.model_path);if(token!==state.renderToken||!state.objects.has(item.id))return;const model=result.scene;const box=new THREE.Box3().setFromObject(model);const size=box.getSize(new THREE.Vector3());if(Math.min(size.x,size.y,size.z)<.0001)throw new Error('Bad model size');const f=Math.min(p.width/size.x,p.height/size.y,p.depth/size.z);model.scale.multiplyScalar(f);model.updateMatrixWorld(true);const scaledBox=new THREE.Box3().setFromObject(model);const center=scaledBox.getCenter(new THREE.Vector3());model.position.x-=center.x;model.position.z-=center.z;model.position.y-=scaledBox.min.y;group.clear();group.add(model);model.traverse(o=>{if(o.isMesh){o.castShadow=true;o.receiveShadow=true}})}catch(e){console.warn('3D model failed to load; retaining labeled size placeholder.',e)}}}
async function rebuildFurniture(){if(!state.scene)return;cleanObjects();state.renderToken++;const token=state.renderToken;await Promise.all(state.items.map(item=>buildInstance(item,token)));renderPlaced()}
function selectItem(id){const changed=state.selected!==id;if(changed)clearReplacements();state.selected=id;const group=state.objects.get(id);if(group)state.transform.attach(group);renderPlaced();document.querySelectorAll('.tool').forEach(x=>x.classList.remove('selected'));$('move-mode').classList.add('selected');state.transform.setMode('translate');state.transform.showX=true;state.transform.showZ=true;state.transform.showY=false;if(changed)queueMicrotask(findReplacements)}
function addFurniture(id){if(!state.current){notify('Create or open a room first',true);return}const p=state.products.find(x=>x.id===id);if(!p)return;const w=state.current.width,d=state.current.depth;let position=null;for(let z=-d/2+p.depth/2+.1;z<=d/2-p.depth/2-.1;z+=.45){for(let x=-w/2+p.width/2+.1;x<=w/2-p.width/2-.1;x+=.45){if(state.items.every(item=>{const a=state.products.find(v=>v.id===item.product_id);return !a||Math.abs(item.x-x)>(a.width+p.width)/2+.15||Math.abs(item.z-z)>(a.depth+p.depth)/2+.15})){position={x,z};break}}if(position)break}if(!position){notify('No free space found. Adjust room dimensions or remove an item.',true);return}const item={id:crypto.randomUUID(),product_id:id,x:Number(position.x.toFixed(3)),z:Number(position.z.toFixed(3)),rotation:0};state.items.push(item);buildInstance(item,state.renderToken).then(()=>selectItem(item.id));renderPlaced();notify('Item added. Move it with the gizmo, then save the design.')}
function renderPlaced(){const total=state.items.reduce((sum,x)=>sum+Number(state.products.find(p=>p.id===x.product_id)?.price_dzd||0),0);$('design-total').textContent=money(total);$('replacement-find').disabled=!state.selected;const id=state.selected;const item=state.items.find(x=>x.id===id);const p=state.products.find(x=>x.id===item?.product_id);$('placed-list').innerHTML=state.items.map(x=>{const prod=state.products.find(p=>p.id===x.product_id);return `<div class="placed-entry"><span>${safe(prod?.name||'Unknown product')}</span><button data-select="${safe(x.id)}">Select</button></div>`}).join('')||'<p class="hint">No furniture placed yet.</p>';document.querySelectorAll('[data-select]').forEach(el=>el.addEventListener('click',()=>selectItem(el.dataset.select)));$('selected-details').innerHTML=p?`<div class="selection-meta"><strong>${safe(p.name)}</strong><br>Real product size: ${p.width}×${p.depth}×${p.height} m<br>Position: ${item.x.toFixed(2)}, ${item.z.toFixed(2)} m<br><label>Rotation (degrees)<input id="selected-rotation" type="range" min="-180" max="180" value="${Math.round(item.rotation*180/Math.PI)}"></label>${p.model_path?'Generated GLB (unverified)':'Preview block — generate a 3D model in Seller Studio'}</div>`:'Select a piece of furniture to edit its position.';if(item&&p)$('selected-rotation').addEventListener('input',(e)=>{item.rotation=Number(e.target.value)*Math.PI/180;const entry=state.objects.get(item.id);if(entry)entry.rotation.y=item.rotation})}
button('orbit-mode',()=>{state.transform.detach();state.selected=null;clearReplacements();renderPlaced();setTool('orbit-mode')});
function setTool(id){for(const name of ['orbit-mode','move-mode','rotate-mode'])$(name).classList.toggle('selected',name===id)}
button('move-mode',()=>{if(!state.selected){notify('Select a furniture item first.');return}state.transform.setMode('translate');state.transform.showX=true;state.transform.showZ=true;state.transform.showY=false;setTool('move-mode')});
button('rotate-mode',()=>{if(!state.selected){notify('Select a furniture item first.');return}state.transform.setMode('rotate');state.transform.showX=false;state.transform.showZ=false;state.transform.showY=true;setTool('rotate-mode')});
button('remove-item',()=>{if(!state.selected)return;state.items=state.items.filter(x=>x.id!==state.selected);const obj=state.objects.get(state.selected);if(obj)state.itemsGroup.remove(obj);state.objects.delete(state.selected);state.transform.detach();state.selected=null;clearReplacements();renderPlaced();notify('Object removed. Save your design to persist.');});
refreshProducts().catch(e=>notify(e.message,true));

function designSettings(){
 const raw=$('design-budget').value.trim();
 const budget=raw?Number(raw):null;
 if(budget!==null&&(!Number.isSafeInteger(budget)||budget<1||budget>100000000))throw Error('Enter a whole DZD budget between 1 and 100,000,000.');
 return {budget_dzd:budget,use_ai:$('design-engine').value==='ai',allow_previews:$('design-previews').checked};
}
let replacementSequence=0;
function clearReplacements(){replacementSequence++;$('replacement-options').replaceChildren()}
function sceneFingerprint(){return JSON.stringify(state.items)}
async function generateDesign(){
 if(!state.current){notify('Create a room first.',true);return}
 const btn=$('design-plan');
 if(btn.disabled)return;
 btn.disabled=true;
 const project=state.current.id,before=sceneFingerprint();
 try{
  const settings=designSettings();
  if(state.items.length&&!confirm('Replace the current layout with a new design? Save the current design first if you wish to retain it.'))return;
  if(settings.use_ai&&!confirm('Use WaveSpeed AI to analyze a reduced room photo and product catalog? Cached identical requests are reused; new calls may consume credits.'))return;
  $('design-status').textContent='Selecting catalog products and checking available space…';
  const result=await json('/projects/'+project+'/design/plan',settings);
  if(state.current?.id!==project||sceneFingerprint()!==before){notify('Design proposal discarded because the room or its layout changed.',true);return}
  const status=result.method+' · '+result.candidate_count+' candidates · '+result.items.length+' placed · '+money(result.total_minor/100);
  $('design-status').textContent=status+(result.cache_hit?' · cached (no new ranking request)':'')+' · '+result.notice;
  if(!result.items.length){notify('No compatible furniture found. Publish stocked products, enable previews or adjust your budget.',true);return}
  await refreshProducts();
  if(state.current?.id!==project||sceneFingerprint()!==before)return;
  state.items=result.items.map(x=>({...x}));clearReplacements();
  await rebuildFurniture();renderPlaced();
  notify('Design generated from real catalog products. Review the result, then save.');
 }catch(e){$('design-status').textContent=e.message;notify(e.message,true)}
 finally{btn.disabled=false}
}
button('design-plan',generateDesign);
async function findReplacements(){
 const btn=$('replacement-find'),id=state.selected,project=state.current?.id;
 if(!id||!project)return;
 const sequence=++replacementSequence;
 btn.disabled=true;
 $('replacement-options').textContent='Searching for compatible alternatives…';
 const snapshot=sceneFingerprint();
 try{
  const settings=designSettings();
  const request={...settings,use_ai:false,items:state.items,item_id:id,cheaper_only:$('cheaper-only').checked};
  const result=await json('/projects/'+project+'/design/replacements',request);
  if(sequence!==replacementSequence||state.current?.id!==project||state.selected!==id||sceneFingerprint()!==snapshot){if(sequence===replacementSequence)$('replacement-options').textContent='Layout changed. Find replacements again.';return}
  const panel=$('replacement-options');panel.replaceChildren();
  if(!result.options.length){panel.textContent='No same-category alternative fits this position, stock and budget.';return}
  for(const opt of result.options){
   const row=document.createElement('div');row.className='catalog-item';
   const image=document.createElement('img');image.src=opt.image_path;image.alt=opt.name;
   const info=document.createElement('div');info.className='grow';
   const name=document.createElement('strong');name.textContent=opt.name;
   const desc=document.createElement('small');desc.textContent=money(opt.price_minor/100)+' · '+opt.style+' · '+(opt.savings_minor>0?'Save '+money(opt.savings_minor/100):'Room total '+money(opt.scene_total_minor/100));
   info.append(name,desc);
   if(opt.potential_group_price_minor!==null){const group=document.createElement('small');group.textContent='Potential group price '+money(opt.potential_group_price_minor/100)+' (conditional)';info.append(group)}
   const choose=document.createElement('button');choose.className='btn btn-outline';choose.textContent='Replace';
   choose.onclick=async()=>{
    if(sequence!==replacementSequence||state.current?.id!==project||state.selected!==id||sceneFingerprint()!==snapshot){clearReplacements();notify('Layout changed. Find replacements again.',true);return}
    choose.disabled=true;
    try{
     const check=await json('/projects/'+project+'/design/replacements',request);
     const verified=check.options.find(x=>x.product_id===opt.product_id);
     if(!verified||sequence!==replacementSequence||state.current?.id!==project||sceneFingerprint()!==snapshot||state.selected!==id){clearReplacements();notify('Availability or layout changed; find alternatives again.',true);return}
     state.items=state.items.map(x=>x.id===id?verified.item:x);clearReplacements();await rebuildFurniture();selectItem(id);
     notify('Furniture replaced. The rest of the room is unchanged. Save to keep it.');
    }catch(e){notify(e.message,true)}finally{choose.disabled=false}
   };
   row.append(image,info,choose);panel.append(row);
  }
 }catch(e){if(sequence===replacementSequence){$('replacement-options').textContent=e.message;notify(e.message,true)}}
 finally{if(sequence===replacementSequence)btn.disabled=!state.selected}
}
button('replacement-find',findReplacements);
for(const id of ['cheaper-only','design-budget','design-previews'])$(id).addEventListener('change',()=>{if(state.selected)findReplacements()});
