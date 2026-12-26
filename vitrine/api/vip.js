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
  <title>Grupo VIP ${safeName} — Ofertas Verificadas</title>
  <meta name="description" content="Entre gratuitamente no Grupo VIP ${safeName} e receba ofertas verificadas com até 60% OFF antes de esgotar." />
  <meta name="robots" content="noindex, nofollow" />
  ${pixelScript}
  <style>
    :root { color-scheme: light; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: linear-gradient(160deg, #0f172a 0%, #1e293b 55%, #064e3b 100%);
      color: #f8fafc;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1.25rem;
    }
    .card {
      width: 100%;
      max-width: 440px;
      background: #ffffff;
      color: #0f172a;
      border-radius: 20px;
      padding: 2rem 1.5rem;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.35);
      text-align: center;
    }
    .badge {
      display: inline-block;
      background: #dcfce7;
      color: #166534;
      font-weight: 700;
      font-size: 0.78rem;
      letter-spacing: 0.04em;
      padding: 0.35rem 0.75rem;
      border-radius: 999px;
      text-transform: uppercase;
      margin-bottom: 0.9rem;
    }
    h1 {
      margin: 0 0 0.65rem 0;
      font-size: 1.5rem;
      line-height: 1.25;
      color: #0f172a;
    }
    .subtitle {
      margin: 0 0 1.25rem 0;
      font-size: 0.95rem;
      color: #475569;
      line-height: 1.45;
    }
    .perks {
      list-style: none;
      padding: 0;
      margin: 0 0 1.5rem 0;
      text-align: left;
      display: grid;
      gap: 0.55rem;
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 12px;
      padding: 0.95rem 1rem;
      font-size: 0.88rem;
      color: #1e293b;
    }
    .btn-vip {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.5rem;
      width: 100%;
      padding: 1rem 1.25rem;
      border-radius: 12px;
      background: #16a34a;
      color: #ffffff;
      font-weight: 800;
      font-size: 1.02rem;
      text-decoration: none;
      box-shadow: 0 10px 24px rgba(22, 163, 74, 0.35);
      transition: transform 0.12s ease, background 0.15s ease;
    }
    .btn-vip:hover { background: #15803d; transform: translateY(-1px); }
    .note {
      margin-top: 1rem;
      font-size: 0.78rem;
      color: #64748b;
    }
    .back-link {
      display: inline-block;
      margin-top: 0.85rem;
      font-size: 0.82rem;
      color: #0284c7;
      text-decoration: none;
      font-weight: 600;
    }
  </style>
</head>
<body>
  <main class="card">
    <span class="badge">Grupo VIP 100% Gratuito</span>
    <h1>${safeName}</h1>
    <p class="subtitle">Receba diariamente os maiores achados e cupons verificados do Mercado Livre, Shopee e Amazon antes de esgotar.</p>
    <ul class="perks">
      <li>✅ Links 100% diretos para lojas oficiais</li>
      <li>✅ Descontos reais verificados (sem spam e sem chat travado)</li>
      <li>✅ Você pode sair quando quiser com 1 clique</li>
    </ul>
    <a id="vip-cta" class="btn-vip" href="${safeUrl}" rel="noopener noreferrer">
      Entrar no Grupo VIP no WhatsApp →
    </a>
    <div id="vip-status" class="note">${isPreview ? 'Modo prévia: redirecionamento automático pausado.' : 'Abrindo o WhatsApp automaticamente em instantes...'}</div>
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
          setTimeout(fireLeadAndGo, 120);
        }
      });
      ${isPreview ? '' : `
      // Redirecionamento automático rápido (~1.1s) após disparo do Pixel PageView para maximizar entradas no WhatsApp
      setTimeout(fireLeadAndGo, 1100);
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
