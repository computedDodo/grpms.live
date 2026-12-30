(() => {
  const modal = document.querySelector('#feedback');
  const profile = document.querySelector('#student-profile');
  const body = document.querySelector('#profile-body');
  const feedback = (message, kind='danger') => {
    modal.dataset.kind = kind;
    modal.querySelector('h2').textContent = ({success:'Success', warning:'Please review', info:'Notice'})[kind] || 'Action unsuccessful';
    modal.querySelector('p').textContent = message;
    if (!modal.open) modal.showModal();
  };
  window.portalFeedback = feedback;
  const notices = [...document.querySelectorAll('[data-feedback]')];
  if (notices.length) {
    const kind = ['danger','error','warning','success','info'].find(k=>notices.some(n=>n.dataset.feedback===k));
    feedback(notices.map(n=>n.textContent.trim()).join('\n\n'),kind);
    notices.forEach(n=>n.remove());
  }
  const lock = el => {
    if (!el) return;
    el.dataset.busy='yes';
    el.setAttribute('aria-busy','true');
    el.setAttribute('aria-disabled','true');
  };
  const unlock = el => {
    if (!el) return;
    delete el.dataset.busy;
    el.removeAttribute('aria-busy');
    el.removeAttribute('aria-disabled');
  };
  window.addEventListener('pageshow',()=>document.querySelectorAll('[data-busy]').forEach(unlock));
  async function load(url, options={}) {
    const controller = new AbortController();
    const timeout = setTimeout(()=>controller.abort(),25000);
    try {
      const r=await fetch(url,{...options,headers:{Accept:'application/json'},signal:controller.signal});
      if (r.redirected) throw Error('Session expired or access changed. Refresh and sign in again.');
      if (!r.ok) {
        const data=await r.json().catch(()=>({}));
        throw Error([data.message||'Request failed',data.detail||('HTTP '+r.status)].join('\n'));
      }
      return options.method ? await r.json() : await r.text();
    } finally { clearTimeout(timeout); }
  }
  const problem = e => feedback(e instanceof TypeError || e.name==='AbortError' ?
      'Connection interrupted. Check your connection and the record before trying again.' : e.message);
  document.addEventListener('click',async event=>{
    const target=event.target.closest('button,a');
    if (!target) return;
    if (target.dataset.busy) {event.preventDefault();return;}
    if (target.hasAttribute('data-close')) target.closest('dialog').close();
    if (target.dataset.open) document.getElementById(target.dataset.open).showModal();
    if (target.hasAttribute('data-remove')) target.closest('.portal-fields').remove();
    if (target.hasAttribute('data-add')) {
      const fields=body.querySelector('[data-fields]');
      if (fields.children.length>=12) return feedback('You can add up to 12 fields.','warning');
      fields.append(body.querySelector('template').content.cloneNode(true));
      fields.lastElementChild.querySelector('input').focus();
    }
    if (target.matches('a.g6-btn[href], a.g6-badge[href]') && !event.defaultPrevented &&
        !target.target && !target.hasAttribute('download') && target.origin === location.origin &&
        !target.hash && !event.ctrlKey && !event.metaKey && !event.shiftKey) {
      lock(target);
      setTimeout(()=>unlock(target),5000);
    }
    if (target.dataset.profile) {
      lock(target);
      try {
        body.innerHTML=await load(target.dataset.profile);
        profile.showModal();
      } catch(e) {problem(e);} finally {unlock(target);}
    }
  });
  document.addEventListener('submit',async event=>{
    const form=event.target;
    if (event.defaultPrevented || form.target==='_blank') return;
    if (form.dataset.busy) {event.preventDefault();return;}
    const button=event.submitter;
    lock(form);lock(button);
    // Preserve the clicked button's name and value in the native POST.
    if (!form.hasAttribute('data-profile-form')) {
      setTimeout(()=>{unlock(form);unlock(button);},30000);
      return;
    }
    event.preventDefault();
    try {
      const result=await load(form.action,{method:'POST',body:new FormData(form)});
      profile.close();
      feedback(result.message,'success');
      if(result.updated) modal.addEventListener('close',()=>location.reload(),{once:true});
    } catch(e) {problem(e);} finally {unlock(form);unlock(button);}
  });
})();
