// Links the DVM Suite pages to your real machines running DVM Manager.
// Addresses are kept in this browser only.
(() => {
  const KEY = 'dvm-machines';
  const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
  const write = m => { try { localStorage.setItem(KEY, JSON.stringify(m)); } catch {} };
  const clean = u => { try { const x = new URL(/^https?:\/\//i.test(u) ? u : 'https://' + u); return /^https?:$/.test(x.protocol) ? x.origin : null; } catch { return null; } };
  // suite page -> the matching DVM Manager page
  const MAP = {
    overview: ['diagnose', 'Diagnose'], sites: ['channel', 'Channel'], radios: ['radios', 'Radios'], tgs: ['network', 'Network'],
    kmf: ['keys', 'Keys'], alarms: ['diagnose', 'Diagnose'], logs: ['logs', 'Log'], fne: ['network', 'Network'], config: ['settings', 'Settings'], nodes: ['network', 'Network'],
    dash: ['diagnose', 'Diagnose'], chans: ['channel', 'Channel'], modem: ['channel', 'Channel'], net: ['diagnose', 'Diagnose'], svcs: ['system', 'System'], hosts: ['channel', 'Channel'], tgcfg: ['network', 'Network'], users: ['system', 'System'], deploy: ['system', 'System'], updates: ['system', 'System'], system: ['system', 'System']
  };
  const link = (m, page, text) => { const a = document.createElement('a'); a.href = m.url + '/#' + page; a.target = '_blank'; a.rel = 'noopener noreferrer'; a.textContent = text; return a; };

  // Strip at the top of DVM Center and the site manager, following the open page.
  const strip = document.getElementById('live-strip');
  if (strip) {
    const draw = v => {
      const [page, name] = MAP[v] || ['diagnose', 'Diagnose'], ms = read();
      strip.replaceChildren(ms.length ? 'This page is a simulation. Real one: ' : 'This page is a simulation. ');
      ms.forEach((m, i) => strip.append(i ? ', ' : '', link(m, page, name + ' on ' + m.name)));
      if (!ms.length) { const a = document.createElement('a'); a.href = 'index.html#machines'; a.textContent = 'Add your real machine'; strip.append(a); }
    };
    draw(document.querySelector('#nav button.on')?.dataset.v || '');
    new MutationObserver(() => draw(document.querySelector('#nav button.on')?.dataset.v || '')).observe(document.getElementById('nav'), { subtree: true, attributes: true, attributeFilter: ['class'] });
  }

  // List on the landing page.
  const list = document.getElementById('live-list'), form = document.getElementById('live-form');
  if (list && form) {
    const draw = () => {
      list.replaceChildren(...read().map((m, i) => {
        const d = document.createElement('div'), b = document.createElement('button');
        b.textContent = 'Remove'; b.type = 'button'; b.setAttribute('aria-label', 'Remove ' + m.name);
        b.onclick = () => { const a = read(); a.splice(i, 1); write(a); draw(); };
        d.append(link(m, 'diagnose', m.name), ...[['rekey', 'Rekeying'], ['radios', 'Radios'], ['keys', 'Keys'], ['channel', 'Channel'], ['logs', 'Log']].map(([p, t]) => link(m, p, t)), b);
        return d;
      }));
    };
    form.onsubmit = e => {
      e.preventDefault();
      const url = clean(form.url.value.trim()), msg = document.getElementById('live-msg');
      if (!url) { msg.textContent = 'That address does not look right. Example: https://192.168.1.50:8443'; return; }
      msg.textContent = '';
      write([...read().filter(m => m.url !== url), { url, name: form.mname.value.trim() || new URL(url).hostname }]);
      form.reset(); draw();
    };
    draw();
  }
})();
