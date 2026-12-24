// Read the final Chromium layout without changing nodes, attributes or styles.
({nodes, assets}) => {
  const findings = [], counts = {}, positions = [];
  const css = e => getComputedStyle(e);
  const rect = e => {
    const r = e.getBoundingClientRect();
    return [r.left, r.top, r.right, r.bottom].map(Math.round);
  };
  const standalone = !document.querySelector('[data-slot]');
  if (standalone) for (const node of Object.values(nodes)) node.slot='s1';
  const slot = e => standalone && e ? 's1' : e?.closest('[data-slot]')?.dataset.slot || null;
  const path = el => {
    const parts = [];
    for (let e=el; e && e!==document.body; e=e.parentElement) {
      if (e.dataset.slot) {
        parts.unshift('[data-slot="'+CSS.escape(e.dataset.slot)+'"]'); break;
      }
      parts.unshift(e.localName+':nth-child('+([...e.parentElement.children].indexOf(e)+1)+')');
    }
    return parts.join(' > ') || 'body';
  };
  const add = (code, e, details, level='review') => findings.push({
    code, level, slot:slot(e), selector:path(e), box:rect(e),
    node:e.closest('[data-t]')?.dataset.t || null, ...details
  });
  const active = e => {
    for(let p=e; p; p=p.parentElement) {
      const s=css(p);
      if(s.display==='none'||s.opacity==='0'||s.contentVisibility==='hidden')return false;
    }
    return css(e).visibility==='visible';
  };
  // Check a selector list as a whole. Ignore interaction states and pseudo elements.
  function scan(rules, root) {
    for (const rule of rules) {
      if (rule instanceof CSSMediaRule) {
        if(matchMedia(rule.conditionText).matches) scan(rule.cssRules,root);
      } else if(rule instanceof CSSSupportsRule) {
        if(CSS.supports(rule.conditionText)) scan(rule.cssRules,root);
      } else if (rule.constructor.name==='CSSScopeRule') {
        if(!rule.start || rule.end) continue;
        for(const scope of root.querySelectorAll(rule.start)) scan(rule.cssRules,scope);
      } else if (rule.constructor.name==='CSSLayerBlockRule') {
        scan(rule.cssRules,root);
      } else if (rule instanceof CSSStyleRule) {
        const sel=rule.selectorText;
        if(!sel || /::|:(hover|active|focus[\w-]*|visited|checked|target|disabled|enabled|invalid|valid|after|before)\b|&/.test(sel))continue;
        let hit;
        try { hit=root.querySelector(sel) || (root!==document && root.matches(sel)); }
        catch { continue; }
        counts.rules++;
        if(!hit) {
          const local=root===document?document.body:root;
          const token=sel.match(/[#.]([\w-]+)(?:\s+\w+)?$/)?.[1];
          const name=token?.replace(/^s\d+-/,'');
          const candidate=name && local.querySelector('.'+CSS.escape(name)+',#'+CSS.escape(name));
          add('unmatched_selector',candidate||local,{
            cssSelector:sel, declaration:rule.style.cssText.slice(0,300),
            candidate:candidate?path(candidate):null
          },'observed');
        }
      }
    }
  }
  counts.rules=0;
  for(const sheet of document.styleSheets) {
    if(sheet.disabled || (sheet.media.length && !matchMedia(sheet.media.mediaText).matches))continue;
    try { scan(sheet.cssRules,document); } catch(err) {
      if(err.name!=='SecurityError')throw err;
    }
  }
  function flow(e) {
    return [...e.children].flatMap(c=>{
      const s=css(c);
      if(s.display==='contents')return flow(c);
      return s.display==='none'||['absolute','fixed'].includes(s.position)?[]:[c];
    });
  }
  const flexGrid=e=>/^(inline-)?(flex|grid)$/.test(css(e).display);
  const center = a=>a.slice().sort((x,y)=>x-y)[Math.floor(a.length/2)];
  const media=[...document.querySelectorAll('img,svg')].filter(e=>!e.parentElement.closest('svg')&&active(e));
  const mapped=new Map();
  const occurrences=new Map();
  for(const e of media) {
    const src=e.getAttribute('src');
    if(src && assets[src])occurrences.set(src,(occurrences.get(src)||0)+1);
  }
  counts.media=media.length;
  for (const e of media) {
    const src=e.getAttribute('src'), ref=occurrences.get(src)===1?assets[src]:null;
    const [x,y,r,b]=rect(e), w=r-x,h=b-y;
    const node=e.closest('[data-t]')?.dataset.t;
    const icon=['icon','image'].includes(nodes[node]?.kind) && nodes[node]?.direct;
    const target=ref?.crop || icon || null;
    const info={src, size:[w,h],target};
    if(ref) {
      info.node=ref.id;
      mapped.set(e,{dx:x-target[0],dy:y-target[1],id:ref.id});
    }
    if(e.localName==='img' && !e.naturalWidth) {
      add('image_unloaded',e,info,'observed');continue;
    }
    if(target && Math.min(target[2]-target[0],target[3]-target[1])>=12) {
      const scale=[w/(target[2]-target[0]),h/(target[3]-target[1])];
      if(Math.min(...scale)<.3 || Math.max(...scale)>2.5)
        add('media_scale',e,{...info,scale:scale.map(x=>+x.toFixed(2))});
    } else if(e.localName==='svg' && e.closest('a,button,[role=button]') &&
              Math.min(w,h)>Math.max(96,6*parseFloat(css(e).fontSize))) {
      add('large_control_icon',e,info);
    }
    if(w<=0 || h<=0) {
      if(target) add('collapsed_media',e,info,'observed');
      continue;
    }
    let left=Math.max(0,x),top=Math.max(0,y),right=Math.min(innerWidth,r),bottom=Math.min(innerHeight,b);
    let clip=null;
    for(let p=e.parentElement;p;p=p.parentElement) {
      const s=css(p), [l,t,u,v]=rect(p);
      if(s.overflowX!=='visible' && (l>left || u<right)) {
        left=Math.max(left,l);right=Math.min(right,u);clip=path(p);
      }
      if(s.overflowY!=='visible' && (t>top || v<bottom)) {
        top=Math.max(top,t);bottom=Math.min(bottom,v);clip=path(p);
      }
    }
    const visible=Math.max(0,right-left)*Math.max(0,bottom-top)/(w*h);
    if(visible<.25 && (target || Math.min(w,h)>=16))
      add(visible?'mostly_clipped':'outside_view',e,{...info,clip,visible:+visible.toFixed(3)},visible?'review':'observed');
  }
  counts.containers=0;
  for(const e of document.querySelectorAll(standalone ? 'body *' : '[data-slot] *')) {
    const s=css(e);
    if(!flexGrid(e) && s.position!=='absolute')continue;
    if(!active(e))continue;
    if(flexGrid(e)) {
      counts.containers++;
      const direct=flow(e);
      if(direct.length===1 && !flexGrid(direct[0]) && ![...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())) {
        const wrap=direct[0], kids=flow(wrap);
        const slotRoot=e.parentElement.hasAttribute('data-slot')?'r'+slot(e).slice(1):null;
        const plan=nodes[wrap.dataset.t]||nodes[e.dataset.t]||nodes[slotRoot];
        const grid=s.display.includes('grid');
        const tracks=s.gridTemplateColumns.split(/\s+/).length;
        const expected=plan?.layout?.mode;
        const members=kids.filter(k=>k.dataset.t && Object.hasOwn(plan?.layout?.children||{},k.dataset.t));
        const intended=members.length>=2 || (plan?.layout?.children && Object.keys(plan.layout.children).length===kids.length);
        const axis=grid || s.flexDirection.startsWith('row')?0:1;
        const starts=kids.map(c=>rect(c)[axis]);
        const stacked=kids.length>1 && Math.max(...starts)-Math.min(...starts)<=3;
        if(stacked && ((grid && tracks>1) || (!grid && intended && expected===(axis?'column':'row'))))
          add('layout_wrapper',e,{display:s.display,wrapper:path(wrap),directItems:1,
            nestedItems:kids.length,expected,columns:grid?tracks:undefined,node:plan?.id||null});
      }
    }
    if(s.position!=='absolute')continue;
    const p=e.offsetParent;
    if(!p)continue;
    const rec={slot:slot(e),selector:path(e),containingBlock:path(p),box:rect(e),
      parentBox:rect(p),positionedAncestor:p.dataset.t||null,inset:[s.left,s.top,s.right,s.bottom]};
    positions.push(rec);
    const marks=[...mapped].filter(([m])=>e.contains(m)).map(([,m])=>m);
    const key=e.dataset.t, target=nodes[key]?.direct;
    if(!marks.length && target)marks.push({id:key,dx:rec.box[0]-target[0],dy:rec.box[1]-target[1]});
    const outside=slot(e)&&slot(p)!==slot(e);
    if(!marks.length && !outside)continue;
    const dx=marks.length?center(marks.map(m=>m.dx)):0,dy=marks.length?center(marks.map(m=>m.dy)):0;
    const coherent=marks.filter(m=>Math.abs(m.dx-dx)<=24&&Math.abs(m.dy-dy)<=24);
    if(outside || (Math.max(Math.abs(dx),Math.abs(dy))>=64 && coherent.length>=.7*marks.length))
      add('position_context',e,{...rec,delta:marks.length?[dx,dy]:null,
        evidence:coherent.map(m=>m.id),outsideSlot:!!outside});
  }
  // Only compare unambiguous landmarks in the owning region.
  const links=new Map(), labels=new Map(), candidates=new Map();
  const remember=(map,key,item)=>{
    if(key)map.set(key,map.has(key)?null:item);
  };
  for(const [e,m] of mapped)remember(links,m.id,e);
  const normal=s=>s.trim().replace(/\s+/g,' ');
  for(const e of document.querySelectorAll(standalone ? 'body *' : '[data-slot] *')){
    if(e.dataset.t && nodes[e.dataset.t])remember(candidates,e.dataset.t,e);
    if(e.childElementCount===0 && e.textContent.trim() && active(e))
      remember(labels,slot(e)+'/'+normal(e.textContent),e);
  }
  const textKeys=new Map();
  for(const n of Object.values(nodes)){
    if(n.kind==='text' && n.label)
      remember(textKeys,n.slot+'/'+normal(n.label),n.id);
  }
  for(const n of Object.values(nodes)){
    const key=n.slot+'/'+normal(n.label||'');
    const e=candidates.get(n.id) || (textKeys.get(key)===n.id && labels.get(key));
    if(!links.has(n.id) && e && active(e) && slot(e)===n.slot)links.set(n.id,e);
  }

  // F3. Compare the actual padding edge with the slot origin. Do not count
  // nested reports of the same landmark as independent observations.
  const offsets=new Map();
  for(const [id,e] of links){
    const node=nodes[id], t=node.crop||node.direct;
    if(!e || !t || slot(e)!==node.slot || node.decoration)continue;
    const root=e.closest('[data-slot]');
    let abs=e, unsafe=false;
    for(let a=e;a && a!==root;a=a.parentElement){
      const s=css(a);
      if(s.transform!=='none'||s.translate!=='none'||s.scale!=='none'||s.rotate!=='none'||
         a.scrollTop||a.scrollLeft)unsafe=true;
    }
    while(abs && abs!==root && css(abs).position!=='absolute')abs=abs.parentElement;
    if(unsafe||!abs||abs===root)continue;
    const p=abs.offsetParent;
    if(!p || p===root || slot(p)!==slot(e))continue;
    const r=rect(e);
    if(!offsets.has(p))offsets.set(p,[]);
    offsets.get(p).push({id,e,delta:[r[0]-t[0],r[1]-t[1]]});
  }
  for(const [p,marks] of offsets){
    const root=p.closest('[data-slot]'), b=rect(p), origin=root ? rect(root) : [0,0];
    const shift=[b[0]+p.clientLeft-origin[0],b[1]+p.clientTop-origin[1]];
    const leaves=marks.filter(m=>!marks.some(q=>q!==m && m.e.contains(q.e)));
    const axes=[0,1].filter(i=>Math.abs(shift[i])>=24 &&
      leaves.filter(m=>Math.abs(m.delta[i]-shift[i])<=6).length>=Math.max(2,.75*leaves.length));
    if(axes.length)add('ancestor_offset',p,{shift,axes:axes.map(i=>'xy'[i]),
      landmarks:leaves.map(({id,delta})=>({id,delta}))});
  }

  // F4. Resolve unmarked row wrappers by their uniquely matched descendants.
  const groups=new Map();
  for(const n of Object.values(nodes)){
    if(!n.parent)continue;
    if(!groups.has(n.parent))groups.set(n.parent,[]);
    groups.get(n.parent).push(n);
  }
  for(const [id,kids] of [...groups].reverse()){
    if(links.has(id))continue;
    const items=kids.map(n=>links.get(n.id)).filter(Boolean);
    if(items.length<2)continue;
    let p=items[0].parentElement;
    while(p && !items.every(e=>p.contains(e)))p=p.parentElement;
    if(p && slot(p)===nodes[id].slot && !p.hasAttribute('data-slot'))links.set(id,p);
  }
  for(const [id,kids] of groups){
    const mode=nodes[id].layout?.mode||nodes[id].layout;
    if(!['row','column'].includes(mode) || kids.length<3)continue;
    const axis=Number(mode==='column');
    let run=[];
    function finish(){
      if(run.length<3)return;
      const errors=run.map(x=>x.start-x.expected);
      const steps=errors.slice(1).map((x,i)=>x-errors[i]);
      const first=steps.findIndex(x=>Math.abs(x)>=10);
      if(first<0 || Math.abs(errors.at(-1)-errors[0])<32)return;
      const changes=steps.filter(x=>Math.abs(x)>=10);
      if(changes.some(x=>Math.sign(x)!==Math.sign(changes[0])))return;
      add('sibling_drift',run[first+1].e,{group:id,axis:'xy'[axis],
        pattern:changes.length>=2?'accumulating':'step',first:run[first+1].id,
        items:run.map(({id,start,expected})=>({id,start,expected})),errors,steps});
    }
    for(const n of kids){
      const e=links.get(n.id), t=n.crop||n.direct||n.extent, prev=run.at(-1);
      if(!e||!t||n.decoration||slot(e)!==n.slot){finish();run=[];continue;}
      const start=rect(e)[axis], expected=t[axis];
      if(prev && (prev.kind!==n.kind || prev.e.parentElement!==e.parentElement ||
         expected<=prev.expected || start<=prev.start)){finish();run=[];}
      run.push({e,id:n.id,start,expected,kind:n.kind});
    }
    finish();
  }

  // F5. Hit-testing alone cannot distinguish transparent overlap from paint.
  function opaque(el){
    if(!/^rgb\(/.test(css(el).backgroundColor))return false;
    for(let p=el;p;p=p.parentElement){
      const s=css(p);
      if(+s.opacity<1||s.maskImage!=='none'||s.clipPath!=='none'||
          s.mixBlendMode!=='normal'||s.filter!=='none')return false;
    }
    return true;
  }
  const sections=[...document.querySelectorAll('[data-slot]')];
  const foreground=new Set(Object.values(nodes).filter(n=>n.parent==='root' && n.foreground).map(n=>n.slot));
  for(const e of [...media,...document.querySelectorAll('[data-slot] :is(button,input,select,textarea)')]){
    const owner=nodes[mapped.get(e)?.id] || nodes[e.closest('[data-t]')?.dataset.t];
    if(!slot(e)||!active(e)||e.closest('[aria-hidden=true]')||owner?.decoration)continue;
    const [l,t,r,b]=rect(e);
    if(r-l<8||b-t<8||!sections.some(s=>{
      const [x,y,u,v]=rect(s);
      return slot(s)!==slot(e)&&x<r&&u>l&&y<b&&v>t;
    }))continue;
    const hits=new Map();
    let samples=0;
    for(const i of [1,3,5,7,9])for(const j of [1,3,5,7,9]){
      const stack=document.elementsFromPoint(l+(r-l)*i/10,t+(b-t)*j/10);
      const end=stack.findIndex(a=>e.contains(a));
      if(end<0)continue;
      samples++;
      const cover=stack.slice(0,end).find(a=>slot(a)&&slot(a)!==slot(e)&&!foreground.has(slot(a))&&opaque(a));
      if(cover)hits.set(cover,(hits.get(cover)||0)+1);
    }
    for(const [cover,hitsAt] of hits)if(hitsAt>=4 && hitsAt>=samples*.25)
      add('cross_slot_cover',e,{cover:path(cover),coverSlot:slot(cover),hits:hitsAt,samples});
  }
  counts.absolute=positions.length;
  return {counts,findings,positions,viewport:[innerWidth,innerHeight]};
}
