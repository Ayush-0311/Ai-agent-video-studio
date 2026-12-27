import * as T from '../node_modules/three/build/three.module.js';
const pi=Math.PI, sin=Math.sin,cos=Math.cos;
const smooth=x=>T.MathUtils.smoothstep(x,0,1);
const ball=new T.SphereGeometry(1,32,20), pebble=new T.SphereGeometry(1,12,9);
const mat=new Map();
function group(parent,x=0,y=0,z=0){
  const g=new T.Group();parent.add(g);g.position.set(x,y,z);return g;
}
function mesh(parent,color,x,y,z,w,h,d,geometry=ball){
  if(!mat.has(color))mat.set(color,new T.MeshStandardMaterial({color,roughness:.72}));
  const m=new T.Mesh(geometry,mat.get(color));
  parent.add(m);m.position.set(x,y,z);m.scale.set(w,h,d);
  m.castShadow=m.receiveShadow=true;
  return m;
}
function rod(parent,c,from,to,r){
  const a=new T.Vector3(...from),b=new T.Vector3(...to);
  const m=mesh(parent,c,...a.clone().lerp(b,.5).toArray(),r,a.distanceTo(b)*.5+r,r);
  m.quaternion.setFromUnitVectors(new T.Vector3(0,1,0),b.sub(a).normalize());
  return m;
}
function character(root,p){
  const human=['girl','boy','hero','wizard','princess','person','ninja'].includes(p.kind);
  const rabbit=p.kind==='rabbit', fox=p.kind==='fox', cat=p.kind==='cat', dragon=p.kind==='dragon';
  const c=p.body, coat=p.coat, milk=0xffefd2, black=0x23182e;
  const body=group(root,0,.88),head=group(body,0,1.06);
  const arms=[],legs=[],eyes=[],ears=[];
  mesh(body,coat,0,.12,0,.49,.57,.4);
  mesh(body,0x372d51,0,-.2,0,.44,.25,.36);
  mesh(body,0xffb62a,0,.14,.4,.055,.055,.032);
  mesh(body,0xffb62a,0,-.035,.36,.045,.045,.033);
  const scarf=p.scarf;
  mesh(body,scarf,0,.52,0,.55,.155,.47);
  mesh(body,scarf,-.33,.34,.35,.12,.32,.092).rotation.z=-.35;
  mesh(head,c,0,0,0,.762,.696,.68);
  if(p.kind==='creature'){
    head.scale.set(p.wide,p.tall,1);
    for(let i=0;i<p.crest;i++){
      const a=(i-(p.crest-1)*.5)*.145;
      mesh(head,p.scarf,a,.34-a*a,.573,.045,.083,.024).rotation.z=-a;
    }
  }
  if(p.visor){
    for(const side of [-1,1]){
      const lens=mesh(head,0x4adcef,side*.269,.03,.652,.25,.187,.09);
      lens.material=lens.material.clone();
      lens.material.transparent=true; lens.material.opacity=.42;
      mesh(head,0x223047,side*.269,.03,.696,1,1,1,new T.TorusGeometry(.202,.022,10,36)).scale.set(1.18,.9,1);
    }
    rod(head,0x223047,[-.055,.05,.70],[.055,.05,.70],.02);
  }
  for(const side of [-1,1]){
    if(p.antenna){
      rod(head,coat,[side*.21,.58,0],[side*.33,1.02,-.06],.029);
      mesh(head,scarf,side*.33,1.02,-.06,.09,.09,.09);
    }
    if(p.jetpack){
      mesh(body,0x374864,side*.26,.21,-.39,.21,.52,.21);
      mesh(body,0xf49033,side*.26,-.21,-.39,.14,.13,.14);
    }
  }
  if(p.spikes)for(let i=-2;i<=2;i++){
    const spike=mesh(head,i%2?0xff5427:0xffbd33,.205*i,.72-.043*i*i,-.045,.184,.41-.052*Math.abs(i),.19,new T.ConeGeometry(1,2,20));
    spike.rotation.z=-i*.22;
  }
  if(p.armor){
    mesh(body,0x243055,0,.053,.042,.526,.41,.417);
    mesh(body,0xffcf6e,0,.112,.467,.145,.145,.039,new T.OctahedronGeometry(1));
  }
  if(human){
    mesh(head,p.hair,0,.22,-.13,.807,.615,.685);
    for(let i=-3;i<=3;i++){
      mesh(head,p.hair,i*.196,.49-.025*i*i,.47-.036*i*i,.215,.19,.17).rotation.z=-.36;
      if(['girl','princess'].includes(p.kind)&&Math.abs(i)===3)
        mesh(head,p.hair,i*.258,-.07,-.19,.235,.52,.26);
    }
  }
  for(const side of [-1,1]){
    const s=side;
    const ear=group(head,s*(human?.716:.45),human?-.04:.47,0);
    ears.push(ear);
    if(p.kind==='creature')ear.scale.y=p.ears;
    if(p.horns){
      const horn=group(head,s*.53,.35,-.11);
      rod(horn,0xf9bb56,[0,0,0],[s*.31,.23,0],.139);
      mesh(horn,0xffecae,s*.34,.465,0,.142,.319,.141,new T.ConeGeometry(1,2,24)).rotation.z=-s*.18;
    }
    if(fox||cat||dragon){
      const cone=new T.ConeGeometry(1,2,32);
      mesh(ear,dragon?0xffbf43:c,0,.21,0,.295,.46,.22,cone);
      mesh(ear,0xff958a,0,.205,.108,.173,.298,.113,cone);
    }else{
      const len=human?.15:rabbit?.568:p.kind==='dog'?.49:.235;
      mesh(ear,c,0,len*.56,0,human?.13:.212,len,.144);
      if(!human)mesh(ear,0xff9c98,0,len*.56,.071,.137,len*.79,.09);
    }
    if(!human){
      mesh(head,milk,s*.245,-.215,.46,.396,.316,.194);
    }
    const eye=group(head,s*.292,.022,.613);
    eyes.push(eye);
    eye.rotation.y=s*.33;
    mesh(eye,black,0,0,0,.109,.15,.061);
    mesh(eye,0xffffff,-.025,.05,.057,.034,.038,.015);
    mesh(eye,0xffcc87,.035,-.069,.051,.015,.015,.012);
    mesh(head,human?0xe98070:0xff9983,s*.461,-.17,.516,.099,.051,.027).rotation.y=s*.56;
    mesh(head,human?p.hair:0x763320,s*.30,.25,.579,.105,.028,.034).rotation.z=-s*.21;
    const arm=group(body,s*.415,.335,0);
    arms.push(arm);
    if(p.armor){
      mesh(arm,0xffcf64,0,-.07,0,.221,.205,.23);
      mesh(arm,0x373755,0,-.51,0,.204,.192,.222);
    }
    mesh(arm,coat,0,-.23,0,.157,.341,.173);
    mesh(arm,c,0,-.545,0,.145,.164,.152);
    mesh(arm,c,-s*.092,-.49,.097,.068,.095,.072);
    const leg=group(body,s*.215,-.228,0);
    legs.push(leg);
    mesh(leg,0x392f53,0,-.20,0,.159,.286,.157);
    mesh(leg,0x643238,0,-.464,.081,.202,.177,.275);
    mesh(leg,0xf6c070,0,-.557,.09,.206,.083,.28);
    if(dragon||p.wings)mesh(body,dragon?c:milk,s*.615,.26,-.28,.26,.56,.1).rotation.z=-s*.64;
  }
  if(!human)mesh(head,black,0,-.154,.673,.096,.066,.063);
  const mouth=group(head,0,-.269,.657);
  mesh(mouth,0x4b1f35,0,0,0,.103,.075,.024);
  mesh(mouth,0xfe8076,0,-.033,.019,.065,.032,.009);
  const tail=group(body,0,-.21,-.28);
  if(!human){
    rod(tail,c,[0,0,0],[-.67,.45,-.49],rabbit?.14:.201);
    mesh(tail,milk,-.65,.46,-.49,.205,.265,.199).rotation.z=.77;
  }
  if(p.hat||p.kind==='wizard'){
    mesh(head,coat,0,.555,0,.82,.079,.77);
    mesh(head,coat,0,.968,0,.57,.59,.57,new T.ConeGeometry(1,2,36));
    mesh(head,0xffcb40,0,1.54,0,.08,.08,.08);
  }
  if(p.crown||p.kind==='princess'){
    for(let i=-2;i<=2;i++)mesh(head,0xffbd2e,i*.135,.74,-.01,.12,.17+.06*cos(i*pi),.12,new T.ConeGeometry(1,2,12));
  }
  return (t,u,action,voice=0,pose=null)=>{
    const walk=['walk','run'].includes(action),dance=action==='dance',jump=action==='jump';
    const phase=t*(action==='run'?12:7.3),swing=sin(phase);
    const bounce=walk?.069*Math.abs(swing):.022*sin(t*4);
    const f=jump?Math.max(0,1-((u-.48)/.33)**2):0;
    body.position.y=.88+bounce+f*.93+(dance?.15*Math.abs(swing):0);
    body.rotation.z=dance?.215*swing:.03*sin(t*3);
    head.rotation.set(action==='look'?-.27*smooth(u*2):.041*sin(phase),.17*sin(2*t),.081*sin(t*3));
    tail.rotation.y=.43*sin(t*4);
    mouth.scale.y=.14+voice*1.24;
    for(let i=0;i<2;i++){
      const s=i*2-1;
      eyes[i].scale.y=1-.96*Math.pow(Math.max(0,cos(2.85*t+2)),64);
      ears[i].rotation.z=-s*(p.kind==='dog'?2.64:human?0:.29)+.073*sin(phase+i);
      legs[i].rotation.x=walk?s*swing*.65:dance?s*.34*swing:s*f*.62;
      arms[i].rotation.x=walk?-s*swing*.66:-.22;
      arms[i].rotation.z=s*(.28+f*1.71+(dance?1.44+.65*sin(phase+i*3):0));
      if(i===1&&action==='wave')arms[i].rotation.z= .28+smooth(u*6)*(1.91+.41*swing);
      if(pose){
        const {hit,block,dodge,kick,bow,anticipate}=pose;
        const front=i===1;
        arms[i].rotation.x=-1.02-.5*block-(front?.56*hit:0)+.61*anticipate;
        arms[i].rotation.z=s*(.32+.28*block);
        arms[i].scale.y=1+(front?.48*hit:0);
        legs[i].rotation.x=front?-1.48*kick:.17*kick;
        legs[i].rotation.z=s*(.17+.17*dodge);
        body.position.y=.86+.025*sin(t*8)-.27*dodge-.10*anticipate;
        body.rotation.x=.25*hit-.32*dodge+.48*bow-.18*anticipate;
        body.rotation.y=-.19+.44*hit;
        head.rotation.x=.13*bow-.12*hit;
        continue;
      }
      if(i===1&&action==='look')arms[i].rotation.z= .3+smooth(u*3)*1.19;
    }
  };
}

window.start=async p=>{
  const scene=new T.Scene(),camera=new T.PerspectiveCamera(36,p.w/p.h,.1,80);
  const renderer=new T.WebGLRenderer({antialias:true,preserveDrawingBuffer:true});
  renderer.setSize(p.w,p.h);
  renderer.shadowMap.enabled=true;renderer.shadowMap.type=T.PCFSoftShadowMap;
  const night=p.night;
  scene.background=new T.Color(night?0x50559f:0xffe6bd);
  scene.fog=new T.FogExp2(night?0x635493:0xffecbf,.053);
  scene.add(new T.HemisphereLight(night?0xb1caff:0xfff7ed,0xffceb7,night?1.02:1.65));
  const sun=new T.DirectionalLight(0xffe3bb,night?1.13:2.13);
  sun.position.set(-4,7,3);sun.castShadow=true;
  Object.assign(sun.shadow.camera,{left:-6,right:6,top:6,bottom:-6,near:.1,far:24});
  sun.shadow.mapSize.set(1024,1024);sun.shadow.normalBias=.019;sun.shadow.bias=-.0004;
  scene.add(sun);
  const rim=new T.DirectionalLight(0xffdf94,3);rim.position.set(2,3,-4);scene.add(rim);
  let seed=72;
  function rand(){seed=seed*16807%2147483647;return seed/2147483647}
  const land=p.beach?0xf3d596:p.snow?0xe2f6ff:night?0x256462:0x85bd57;
  mesh(scene,land,0,-.1,0,25,.1,25,new T.BoxGeometry(2,2,2)).castShadow=false;
  const path=mesh(scene,p.snow?0xb0d7ff:0xe8b673,0,-.09,0,14,.1,1.29);path.castShadow=false;
  if(p.beach){
    mesh(scene,0x26c3d7,0,.012,-11,24,.015,9,new T.BoxGeometry(2,2,2));
    for(let i=0;i<14;i++)mesh(scene,0xe4ffff,rand()*22-11,.034,-2-rand()*7,1,.023,.068,pebble);
  }
  if(p.village){
    const box=new T.BoxGeometry(2,2,2);
    for(let i=-5;i<=5;i++){
      const house=group(scene,i*3.5,0,-4.7-rand()*2);
      house.rotation.y=rand()*.42-.21;
      const h=.97+rand()*.32;
      mesh(house,[0xffbd70,0xe38569,0x75c5b1,0xffd49f][(i+5)%4],0,h,0,1.35,h,1.17,box);
      mesh(house,0x9c4739,0,2*h+.57,0,2.28,1.37,2.28,new T.ConeGeometry(1,1,4)).rotation.y=pi/4;
      mesh(house,0x763b32,0,.61,1.18,.31,.61,.036,box);
      for(const side of [-1,1]){
        mesh(house,0x723c3b,side*.86,1.18,1.18,.33,.37,.052,box);
        for(const dx of [-1,1])for(const dy of [-1,1]){
          const windowPane=mesh(house,0xffd868,side*.86+dx*.14,1.18+dy*.16,1.24,.119,.14,.022,box);
          windowPane.material.emissive.set(0xff9033);
        }
      }
    }
  }
  for(let i=0;i<(p.beach?0:56);i++){
    const x=rand()*32-16,z=-3-rand()*16;
    const tree=group(scene,x,0,p.village?z-6:z);
    const h=1.9+rand()*4;
    mesh(tree,0x815039,0,h*.4,0,.21,h*.59,.21,pebble);
    for(let j=0;j<3;j++)
      mesh(tree,p.snow?0xffffff:[0x167766,0x429b64,0x95bf49][j],sin(i+j)*.6,h*(.66+j*.21),0,1.35-j*.21,1.4,1.37,pebble);
  }
  for(let i=0;i<(p.beach?0:115);i++){
    const x=rand()*19-9.5,z=-1.6-rand()*6;
    const r=.31+rand()*.62;
    mesh(scene,p.snow?0xeafaff:[0x528933,0x78af43,0x25936b][i%3],x,.035,z,r,r,r,pebble);
  }
  for(let i=0;i<(p.beach?0:95);i++){
    const x=rand()*12-6,z=i%2?-1-rand()*2:1.35+rand()*1.55;
    if(z>0&&Math.abs(x)<1.79)continue;
    const h=.13+rand()*.28;
    mesh(scene,0x468540,x,h/2,z,.021,h/2,.02,pebble);
    mesh(scene,[0xff7d58,0xffdd52,0xfffaf1,0xc6a0ff][i%4],x,h,z,.087,.071,.086,pebble);
    mesh(scene,0xffb617,x,h+.04,z+.054,.045,.039,.048,pebble);
  }
  const root=group(scene);
  let move;
  if(p.glb){
    const {GLTFLoader}=await import('../node_modules/three/examples/jsm/loaders/GLTFLoader.js');
    const loader=new GLTFLoader(new T.LoadingManager().setURLModifier(url=>{
      if (!/^(blob:|data:)/.test(url))throw Error('Use a self-contained GLB.');
      return url;
    }));
    const file=await loader.parseAsync(Uint8Array.from(atob(p.glb),c=>c.charCodeAt(0)).buffer,'');
    const model=file.scene;
    const box=new T.Box3().setFromObject(model),center=box.getCenter(new T.Vector3());
    const size=box.getSize(new T.Vector3());
    const scale=Math.min(2.85/size.y,3.6/size.x,3.6/size.z);
    if(!Number.isFinite(scale)) throw Error('Empty GLB');
    const pivot=group(root);
    pivot.scale.setScalar(scale);
    model.position.sub(new T.Vector3(center.x,box.min.y,center.z));
    pivot.add(model);
    model.traverse(m=>{if(m.isMesh)m.castShadow=m.receiveShadow=true});
    const mixer=new T.AnimationMixer(model);
    const clip=file.animations.find(a=>a.name.toLowerCase().includes(p.action))||file.animations[0];
    if(clip)mixer.clipAction(clip).play();
    move=(t,u,action)=>{
      mixer.setTime(t);
      if(!clip){
        pivot.rotation.y=action==='dance'?t*3:.18*sin(t*3);
        pivot.position.y=action==='jump'?Math.max(0,1-((u-.5)/.4)**2):.04*Math.abs(sin(t*6));
      }
    };
  }else move=character(root,p);
  const rival=group(scene);
  const opponent=p.opponent?character(rival,p.opponent):null;
  const sparks=group(scene);
  for(let k=0;k<15;k++){
    const a=k*2*pi/15;
    const ray=mesh(sparks,k%2?0xffec6c:0xff8c28,cos(a)*.59,sin(a)*.59,.22,.168,.033,.032,pebble);
    ray.rotation.z=a;
    ray.material.emissive.set(0xff9014);
  }
  sparks.visible=false;
  const star=group(scene);
  const shape=new T.Shape();
  for(let i=0;i<10;i++){
    const a=i*pi/5,r=i%2?.164:.326;
    shape[i?'lineTo':'moveTo'](sin(a)*r,cos(a)*r);
  }
  shape.closePath();
  const gem=mesh(star,0xffb917,0,0,0,1,1,1,new T.ExtrudeGeometry(shape,{depth:.085,bevelThickness:.045,bevelSize:.032,bevelSegments:4}));
  gem.material.emissive.set(0xe67600);
  star.add(new T.PointLight(0xffb12a,3,3));
  star.visible=Boolean(p.star);
  const butterfly=group(scene);
  butterfly.visible=Boolean(p.butterfly);
  const wings=[];
  if(p.butterfly){
    mesh(butterfly,0x331b46,0,0,0,.037,.164,.046);
    for(const s of [-1,1]){
      const wing=group(butterfly);
      wings.push(wing);
      for(const dy of [-1,1]){
        const r=dy>0?.19:.137;
        mesh(wing,0x27224b,s*r,dy*.123,0,r,r,.037);
        mesh(wing,dy>0?0x14d6ff:0x7656fd,s*r,dy*.123,.018,r*.82,r*.78,.033);
        mesh(wing,0xffffff,s*r*1.34,dy*.16,.05,.035,.036,.014);
      }
    }
  }
  const particles=[];
  for(let i=0;i<65;i++){
    const m=mesh(scene,0xffeb78,rand()*9-4.5,rand()*4,rand()*5-4,.023,.023,.023,pebble);
    m.material.emissive.set(0xffcd44);m.castShadow=false;
    particles.push([m,m.position.y]);
  }
  window.drawFrame=i=>{
    const u=i/Math.max(1,p.count-1),t=u*p.seconds;
    const walk=['walk','run'].includes(p.action);
    root.position.x=walk?-2.6+u*2.2:-.4;
    root.rotation.y=walk?1.02-.53*smooth((u-.77)*5):p.action==='look'?.56:.16*sin(t*2);
    move(t,u,p.action,p.speech?.[i]||0);
    root.position.y=p.action==='fly'?.84*sin(pi*u)+.065*sin(4*pi*u):0;
    butterfly.position.set(1+.26*sin(t*2),1.96+.29*sin(t*3),.16);
    butterfly.rotation.z=.24*sin(t*3);
    wings.forEach((wing,j)=>wing.rotation.y=(j?1:-1)*(.6+.53*sin(t*19)));
    const close=p.action==='wave'||p.action==='look';
    star.position.set(.93,p.action==='jump'?1.95+.76*smooth(u*2):1.83+.22*sin(t*3),.21);
    star.rotation.set(.11*sin(t*3),.39*sin(t*3),.18*cos(t*3));
    for(const [k,y] of particles)k.position.y=y+.18*sin(t*2+k.position.x);
    const portrait=p.w/p.h<1;
    const tall=p.kind==='rabbit'||p.kind==='wizard'||p.hat;
    const dist=(tall?(close?6.07:7.1):(close?5.45:6.55))+(portrait?2.45:0)+(['jump','fly'].includes(p.action)?1:0)-.47*u;
    const focus=root.position.x+((p.star||p.butterfly)?.52:.04);
    const angle=(u-.5)*.54+(walk?.42:0);
    camera.position.set(focus+sin(angle)*dist,close?2.1:2.04+.66*cos(u*pi),cos(angle)*dist);
    camera.lookAt(focus,(tall?.18:0)+(close?1.82:['jump','fly'].includes(p.action)?1.94:1.61),0);
    if(opponent){
      const leftAttacks=p.action!=='evade';
      const duel=['strike','evade','kick'].includes(p.action);
      const k=p.action==='kick';
      const pulse=(center,width)=>Math.exp(-(((u-center)/width)**2));
      const hit=duel?pulse(.52,.092)+.72*pulse(.8,.066):0;
      const anticipation=duel?pulse(.32,.105)+.56*pulse(.69,.055):0;
      const dodge=p.action==='evade'?hit:0;
      const bow=p.action==='bow'?pulse(.52,.21):0;
      const flash=duel&&p.action!=="evade"?pulse(.545,.045)+.62*pulse(.82,.033):0;
      const leftSpeaks=['guard','evade','bow'].includes(p.action);
      for(const [actor,animate,side] of [[root,move,1],[rival,opponent,-1]]){
        const attacker=(side===1)===leftAttacks;
        const distance=1.57-(p.action==='guard'?.26*smooth(u*2):.26)
          -(attacker?.67*hit-.16*anticipation:-.23*pulse(.6,.09)*(duel?1:0));
        actor.position.set(-side*distance,attacker&&k?.36*hit:0,attacker?0:-dodge*.72);
        actor.rotation.y=side*(1.03+.28*hit-.12*bow);
        animate(t+(side===1?0:.37),u,p.action,leftSpeaks===(side===1)?p.speech?.[i]||0:0,
          {hit:attacker&&!k?hit:0,block:attacker?0:hit,kick:attacker&&k?hit:0,
           dodge:attacker?0:dodge,anticipate:attacker?anticipation:0,bow});
      }
      sparks.visible=flash>.06;
      sparks.position.set(leftAttacks?.34:-.34,k?1.12:1.36,.54);
      sparks.scale.setScalar(flash);
      const az=.32*sin((u-.5)*pi)*(leftAttacks?1:-1);
      const radius=Math.max(6.55,5.5*1.65/camera.aspect)+.67*cos(pi*u)-.35*hit;
      camera.position.set(radius*sin(az),2.31+.42*cos(t*1.43),radius*cos(az));
      camera.lookAt(0,1.54+.055*flash,0);
    }
    renderer.render(scene,camera);
    return renderer.domElement.toDataURL('image/jpeg',.956).split(',')[1];
  };
};
