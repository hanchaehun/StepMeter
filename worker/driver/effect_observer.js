({key, target, duration}) => {
  let until = 0;
  const result = {dom: false, modal: false, incomplete: false, frameLocal: false};
  const noiseTokens = new Set(['carousel','swiper','slider','slick','banner','ad','MuiTouchRipple-root','MuiTouchRipple-ripple','MuiTouchRipple-child']);
  const roots = new Set();
  const observers = [];
  const known = new Map();
  const cleanups = [];
  const parent = el => el.parentElement || el.getRootNode()?.host || null;
  const contains = (ancestor, node) => {for (let e=node;e;e=parent(e)) if(e===ancestor)return true; return false;};
  // Keep this narrow predicate aligned with collect.js; native target stays unchanged.
function hasVisibleNativeIndicator(el) {
  if (!el.matches('input[type="checkbox"],input[type="radio"]') ||
      getComputedStyle(el).opacity !== "0" || getComputedStyle(el).pointerEvents === "none" ||
      !el.checkVisibility({ visibilityProperty: true }) ||
      !el.parentElement?.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
  const visibleLabels = [...(el.labels || [])].filter(label =>
    label.checkVisibility({ opacityProperty: true, visibilityProperty: true }) &&
    label.getBoundingClientRect().width > 0 && label.getBoundingClientRect().height > 0);
  if (!visibleLabels.length) return false;
  const box = el.getBoundingClientRect();
  return [...el.parentElement.children].some(indicator => {
    if (!indicator.matches("svg,img,canvas") ||
        !indicator.checkVisibility({ opacityProperty: true, visibilityProperty: true })) return false;
    const r = indicator.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.left >= box.left && r.top >= box.top &&
      r.right <= box.right && r.bottom <= box.bottom;
  });
}

  const intersect = (a,b) => ({left:Math.max(a.left,b.left),top:Math.max(a.top,b.top),right:Math.min(a.right,b.right),bottom:Math.min(a.bottom,b.bottom)});
  const nonempty = r => r.right>r.left&&r.bottom>r.top;
  const visible = (el, cached=null) => {
    if (!cached && !el?.isConnected) return false;
    // ADR 0010 §9: native checked changes are visible through the associated
    // label, even when the input itself is hidden/transparent/non-hit-testable.
    if (!cached && el.matches('input[type="checkbox"],input[type="radio"]') &&
        [...(el.labels || [])].some(label => {
          const indicator=['::before','::after'].some(pseudo=>{
            const s=getComputedStyle(label,pseudo);
            return s.content!=='none' && s.content!=='normal' && s.display!=='none' &&
              s.visibility==='visible' && Number(s.opacity)>0 &&
              parseFloat(s.width)>0 && parseFloat(s.height)>0;
          });
          return indicator && getComputedStyle(label).pointerEvents!=='none' && visible(label);
        })) return true;
    let initial=cached || el.getBoundingClientRect();
    if (!cached && el.tagName === 'LABEL' && !nonempty(initial)) {
      const before=getComputedStyle(el,'::before');
      if (before.position==='absolute' && before.content!=='none' && before.content!=='normal' &&
          before.visibility==='visible' && before.display!=='none' && Number(before.opacity)>0) {
        const left=initial.left+parseFloat(before.left), top=initial.top+parseFloat(before.top);
        initial={left,top,right:left+parseFloat(before.width),bottom:top+parseFloat(before.height)};
      }
    }
    let rect={left:initial.left,top:initial.top,right:initial.right,bottom:initial.bottom}, win=el.ownerDocument.defaultView;
    if(!nonempty(rect))return false;
    let node=cached?null:el;
    while(win) {
      // Read geometry at the mutation, not merely when observation was installed.
      for(let e=node;e;e=parent(e)) {
        const style=win.getComputedStyle(e);
        if(style.display==='none'||style.visibility==='hidden'||(Number(style.opacity)===0&&!(e===el&&hasVisibleNativeIndicator(el))))return false;
        if(e!==node) {
          const box=e.getBoundingClientRect();
          if(['hidden','clip','scroll','auto'].includes(style.overflowX))rect={...rect,left:Math.max(rect.left,box.left),right:Math.min(rect.right,box.right)};
          if(['hidden','clip','scroll','auto'].includes(style.overflowY))rect={...rect,top:Math.max(rect.top,box.top),bottom:Math.min(rect.bottom,box.bottom)};
        }
      }
      rect=intersect(rect,{left:0,top:0,right:win.innerWidth,bottom:win.innerHeight});
      if(!nonempty(rect))return false;
      if(win===win.top)return true;
      let frame;
      try {frame=win.frameElement;}catch {frame=null;}
      // Cross-origin parent: this frame cannot read its own place in the page. Judge inside the
      // frame's viewport and say so; the caller checks the frame element from outside.
      if(!frame){result.frameLocal=true;return true;}
      const box=frame.getBoundingClientRect();
      // Axis-aligned CSS scaling is supported. Rotated/skewed frame chains are
      // deliberately unclassified rather than claiming inaccurate visibility.
      for(let e=frame;e;e=parent(e)) {
        const transform=frame.ownerDocument.defaultView.getComputedStyle(e).transform;
        if(transform!=='none') {
          const m=new DOMMatrixReadOnly(transform);
          if(!m.is2D||m.b!==0||m.c!==0||m.a<=0||m.d<=0){result.incomplete=true;return false;}
        }
      }
      const sx=box.width/frame.offsetWidth, sy=box.height/frame.offsetHeight;
      if(!Number.isFinite(sx)||!Number.isFinite(sy))return false;
      rect={left:box.left+(frame.clientLeft+rect.left)*sx,right:box.left+(frame.clientLeft+rect.right)*sx,top:box.top+(frame.clientTop+rect.top)*sy,bottom:box.top+(frame.clientTop+rect.bottom)*sy};
      node=frame;win=frame.ownerDocument.defaultView;
    }
    return false;
  };
  const noisy = el => {
    for(let e=el;e;e=parent(e)) {
      const excluded=['marquee','timer'].includes(e.getAttribute('role')) || e.getAttribute('aria-live')==='off' || [...e.classList].some(c=>noiseTokens.has(c));
      if(excluded && !(target && contains(e,target)))return true;
    }
    return false;
  };
  const meaningful = el => visible(el)&&!noisy(el);
  const active = () => performance.now()<=until;
  const isModal = el => el.matches('dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"]') && visible(el);
  const all = () => [...roots].flatMap(root=>[...root.querySelectorAll('*')]);
  let modalCount=0;
  // Track CSS paint state separately from geometry: moving an iframe or an
  // animation within/outside the viewport is not a visibility-toggle response.
  const cssVisible = el => {
    for(let e=el;e;e=parent(e)) {
      const s=e.ownerDocument.defaultView.getComputedStyle(e);
      if(s.display==='none'||s.visibility==='hidden'||s.visibility==='collapse'||Number(s.opacity)===0)return false;
    }
    return true;
  };
  // Temporal association, not proof of causality: an unrelated mutation within
  // 100 ms of an action can still coincide. Never arm the whole page/window.
  const visibilityCandidates=new Set();
  let lastActionAt=-Infinity;
  const visibilityChanges = () => {
    for(const el of visibilityCandidates) {
      const old=known.get(el), painted=cssVisible(el);
      if(!old||old.painted===painted||noisy(el))continue;
      // Re-check frame clipping at the mutation; a hidden/offscreen frame is noise.
      if(painted ? meaningful(el) : old.meaningful&&visible(el,old.rect))result.dom=true;
      visibilityCandidates.delete(el);
    }
  };
  const remember = () => {for(const el of all())known.set(el,{meaningful:meaningful(el),painted:cssVisible(el),rect:el.getBoundingClientRect()});};
  const modals = () => {const count=all().filter(isModal).length;if(count!==modalCount&&active())result.modal=true;modalCount=count;};
  const removedMeaningful = el => {const old=known.get(el);return old?.meaningful&&visible(el,old.rect);};
  const normalized = text => (text||'').replace(/[\d\s:]/g,'');
  const controlState = () => target?.matches('input[type="checkbox"],input[type="radio"]') ? target.checked : target?.tagName === 'SELECT' ? target.selectedIndex : target && 'value' in target ? target.value : undefined;
  let controlValue = controlState();
  const controlled = el => el===target || (target?.getAttribute('aria-controls')||'').split(/\s+/).includes(el.id) && !!el.id;
  const visit = root => {
    if(roots.has(root))return;roots.add(root);
    const ob = new MutationObserver(records=>{
      if(!active())return;
      // Walk only the mutated subtree (and open shadow roots); revocation scans the small candidate set.
      // Scanning all() per record made heavy animated pages miss the 3 s window (TimeoutError).
      const changed=new Set(records.filter(m=>m.type==='attributes'&&['class','style','hidden'].includes(m.attributeName)).map(m=>m.target));
      const associated=performance.now()-lastActionAt<=100;
      for(const node of changed) {
        if(associated) {
          const stack=[node];
          while(stack.length){const e=stack.pop();visibilityCandidates.add(e);stack.push(...e.children);if(e.shadowRoot)stack.push(...e.shadowRoot.children);}
        } else {
          // A later timer mutation must revoke an earlier authorization too.
          for(const el of visibilityCandidates)if(contains(node,el))visibilityCandidates.delete(el);
        }
      }
      for(const m of records) {
        const el=m.target.nodeType===1?m.target:m.target.parentElement;
        if(m.type==='characterData' && meaningful(el) && normalized(m.oldValue)!==normalized(m.target.data))result.dom=true;
        if(m.type==='attributes' && controlled(el) && meaningful(el) && m.oldValue!==el.getAttribute(m.attributeName))result.dom=true;
        if(m.type==='childList') {
          // Compare replaced text too: ticking clocks often use textContent.
          const removed=[...m.removedNodes], added=[...m.addedNodes];
          const textOnly=[...removed,...added].every(n=>n.nodeType===3);
          if(textOnly) {
            if(meaningful(el)&&normalized(removed.map(n=>n.textContent).join(''))!==normalized(added.map(n=>n.textContent).join('')))result.dom=true;
          } else {
            for(const n of removed)if(n.nodeType===1 && (removedMeaningful(n) || [...n.querySelectorAll('*')].some(removedMeaningful)))result.dom=true;
            for(const n of added)if(n.nodeType===1 && (meaningful(n)||[...n.querySelectorAll('*')].some(meaningful)))result.dom=true;
          }
        }
      }
      discover();visibilityChanges();modals();remember();
    });
    ob.observe(root,{subtree:true,childList:true,characterData:true,characterDataOldValue:true,attributes:true,attributeOldValue:true,attributeFilter:['aria-expanded','aria-selected','aria-checked','disabled','class','open','role','aria-modal','style','hidden']});observers.push(ob);
    const action=()=>{if(active())lastActionAt=performance.now();};
    for(const type of ['pointerdown','click','keydown','input']) {
      root.addEventListener(type,action,true);
      cleanups.push(()=>root.removeEventListener(type,action,true));
    }
    const focus=e=>{if(active()&&e.target.matches?.('input,textarea,select,[contenteditable="true"]')&&meaningful(e.target))result.dom=true;};
    root.addEventListener('focusin',focus,true);cleanups.push(()=>root.removeEventListener('focusin',focus,true));
    const input=e=>{if(e.target===target&&active()&&meaningful(target)&&controlState()!==controlValue){result.dom=true;controlValue=controlState();}};
    for(const type of ['input','change']){root.addEventListener(type,input,true);cleanups.push(()=>root.removeEventListener(type,input,true));}
  };
  const discover = () => {visit(document);let size;do{size=roots.size;for(const el of all())if(el.shadowRoot)visit(el.shadowRoot);}while(size!==roots.size);};
  discover();remember();modalCount=all().filter(isModal).length;
  const scroll=e=>{const el=e.target===document?document.documentElement:e.target;if(active()&&(e.target===document?visible(document.documentElement):meaningful(el)))result.dom=true;};
  document.addEventListener('scroll',scroll,true);cleanups.push(()=>document.removeEventListener('scroll',scroll,true));
  // Capture geometry before removals, including layout changes without mutations.
  const timer=setInterval(()=>{if(active()){discover();visibilityChanges();modals();remember();}},25);
  globalThis[key]={start:()=>{result.dom=false;result.modal=false;lastActionAt=-Infinity;visibilityCandidates.clear();known.clear();remember();modalCount=all().filter(isModal).length;until=performance.now()+duration;},stop:()=>{clearInterval(timer);observers.forEach(o=>o.disconnect());cleanups.forEach(f=>f());delete globalThis[key];return result;}};
}
