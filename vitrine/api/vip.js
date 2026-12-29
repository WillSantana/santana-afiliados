function escapeHtml(str) {
  return String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function sanitizePixelId(raw) {
  const cleaned = String(raw || '').trim();
  return /^\d{5,20}$/.test(cleaned) ? cleaned : '';
}

function renderVipLandingHtml({ groupName, targetUrl, pixelId, origin, isPreview = false }) {
  const safeName = escapeHtml(groupName || 'GARIMPO DE OFERTAS');
  const safeUrl = escapeHtml(targetUrl);
  const safeOrigin = escapeHtml(origin);
  const pixelScript = pixelId
    ? `
    <script>
      !function(f,b,e,v,n,t,s)
      {if(f.fbq)return;n=f.fbq=function(){n.callMethod?
      n.callMethod.apply(n,arguments):n.queue.push(arguments)};
      if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';
      n.queue=[];t=b.createElement(e);t.async=!0;
      t.src=v;s=b.getElementsByTagName(e)[0];
      s.parentNode.insertBefore(t,s)}(window, document,'script',
      'https://connect.facebook.net/en_US/fbevents.js');
      fbq('init', '${pixelId}');
      fbq('track', 'PageView');
    </script>
    <noscript><img height="1" width="1" style="display:none" src="https://www.facebook.com/tr?id=${pixelId}&ev=PageView&noscript=1" /></noscript>
    `
    : '';

  return `<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Grupo VIP ${safeName} — Ofertas da Virada 2027</title>
  <meta name="description" content="Entre gratuitamente no Grupo VIP ${safeName} e receba ofertas verificadas da Virada 2027 com até 60% OFF antes de esgotar." />
  <meta name="robots" content="noindex, nofollow" />
  ${pixelScript}
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(circle at top, #1e3a8a 0%, #0b132b 52%, #050814 100%);
      color: #f8fafc;
      min-height: 100dvh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 0.9rem;
    }
    .card {
      width: 100%;
      max-width: 420px;
      background: #ffffff;
      color: #0f172a;
      border-radius: 20px;
      padding: 1.45rem 1.25rem 1.35rem;
      border: 1.5px solid rgba(212, 175, 55, 0.55);
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45);
      text-align: center;
    }
    .badge {
      display: inline-block;
      background: #fef3c7;
      color: #92400e;
      border: 1px solid #fcd34d;
      font-weight: 800;
      font-size: 0.72rem;
      letter-spacing: 0.04em;
      padding: 0.3rem 0.7rem;
      border-radius: 999px;
      text-transform: uppercase;
      margin-bottom: 0.65rem;
    }
    h1 {
      margin: 0 0 0.4rem 0;
      font-size: 1.38rem;
      line-height: 1.2;
      color: #0b132b;
      letter-spacing: -0.02em;
    }
    .subtitle {
      margin: 0 0 1rem 0;
      font-size: 0.88rem;
      color: #475569;
      line-height: 1.4;
    }
    .btn-vip {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.5rem;
      width: 100%;
      padding: 1.05rem 1.15rem;
      border-radius: 14px;
      background: linear-gradient(135deg, #16a34a 0%, #059669 100%);
      color: #ffffff;
      font-weight: 800;
      font-size: 1.04rem;
      text-decoration: none;
      box-shadow: 0 12px 28px rgba(22, 163, 74, 0.42);
      transition: transform 0.12s ease, filter 0.15s ease;
      animation: pulseCta 1.8s infinite;
    }
    .btn-vip:hover { filter: brightness(1.06); transform: translateY(-1px); }
    @keyframes pulseCta {
      0%, 100% { box-shadow: 0 10px 26px rgba(22, 163, 74, 0.38); }
      50% { box-shadow: 0 12px 34px rgba(22, 163, 74, 0.62); }
    }
    .note {
      margin: 0.7rem 0 1rem;
      font-size: 0.78rem;
      font-weight: 600;
      color: #047857;
    }
    .perks {
      list-style: none;
      padding: 0.8rem 0.9rem;
      margin: 0;
      text-align: left;
      display: grid;
      gap: 0.45rem;
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      font-size: 0.82rem;
      color: #1e293b;
    }
    .back-link {
      display: inline-block;
      margin-top: 0.85rem;
      font-size: 0.8rem;
      color: #0284c7;
      text-decoration: none;
      font-weight: 600;
    }
  </style>
</head>
<body>
  <main class="card">
    <span class="badge">🥂 Especial 2027 · 100% Gratuito</span>
    <h1>${safeName}</h1>
    <p class="subtitle">Toque no botão abaixo para entrar no WhatsApp e receber os maiores descontos reais da Shopee, Mercado Livre e Amazon.</p>
    <a id="vip-cta" class="btn-vip" href="${safeUrl}" rel="noopener noreferrer">
      Entrar no Grupo VIP no WhatsApp →
    </a>
    <div id="vip-status" class="note">${isPreview ? 'Modo prévia: redirecionamento automático pausado.' : '⚡ Abrindo o WhatsApp... se não abrir, toque no botão verde acima.'}</div>
    <ul class="perks">
      <li>✅ Só as 8 melhores ofertas reais do dia (zero spam)</li>
      <li>✅ Links 100% diretos para lojas oficiais verificadas</li>
      <li>✅ Gratuito para sempre — saia quando quiser com 1 clique</li>
    </ul>
    ${isPreview ? `<a class="back-link" href="${safeOrigin}/">Ver vitrine de ofertas do dia</a>` : ''}
  </main>
  <script>
    (function() {
      var btn = document.getElementById('vip-cta');
      if (!btn) return;
      var target = btn.getAttribute('href');
      var leadFired = false;
      function fireLeadAndGo() {
        if (!leadFired && typeof window.fbq === 'function') {
          leadFired = true;
          try {
            window.fbq('track', 'Lead', { content_name: ${JSON.stringify(groupName || 'GARIMPO DE OFERTAS')} });
          } catch (_) {}
        }
        window.location.href = target;
      }
      btn.addEventListener('click', function(e) {
        if (typeof window.fbq === 'function') {
          e.preventDefault();
          setTimeout(fireLeadAndGo, 100);
        }
      });
      ${isPreview ? '' : `
      // Redirecionamento automático rápido (~850ms) após disparo do Pixel PageView
      setTimeout(fireLeadAndGo, 850);
      `}
    })();
  </script>
</body>
</html>`;
}

export default async function handler(req, res) {
  const host = req.headers['x-forwarded-host'] || req.headers.host || 'santana-afiliados.vercel.app';
  const proto = req.headers['x-forwarded-proto'] || 'https';
  const origin = `${proto}://${host}`;
  const preview = req.query && (req.query.preview === '1' || req.query.landing === '1');

  try {
    const offersRes = await fetch(`${origin}/ofertas.json`, { cache: 'no-store' });
    if (offersRes.ok) {
      const payload = await offersRes.json();
      const links = Array.isArray(payload.vip_invite_links) && payload.vip_invite_links.length
        ? payload.vip_invite_links.filter(Boolean)
        : (payload.vip_invite_link ? [payload.vip_invite_link] : []);
      if (links.length > 0) {
        const target = links[0];
        const pixelId = sanitizePixelId(process.env.META_PIXEL_ID || payload.meta_pixel_id);
        res.setHeader('Cache-Control', 'no-store, max-age=0');
        if (pixelId || preview) {
          res.setHeader('Content-Type', 'text/html; charset=utf-8');
          return res.status(200).send(
            renderVipLandingHtml({
              groupName: payload.vip_group_name || 'GARIMPO DE OFERTAS',
              targetUrl: target,
              pixelId,
              origin,
              isPreview: Boolean(preview),
            })
          );
        }
        return res.redirect(302, target);
      }
    }
  } catch {
    // fallback para a home da vitrine
  }

  return res.redirect(302, `${origin}/`);
}
