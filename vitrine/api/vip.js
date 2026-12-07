export default async function handler(req, res) {
  const host = req.headers['x-forwarded-host'] || req.headers.host || 'santana-afiliados.vercel.app';
  const proto = req.headers['x-forwarded-proto'] || 'https';
  const origin = `${proto}://${host}`;

  try {
    const offersRes = await fetch(`${origin}/ofertas.json`, { cache: 'no-store' });
    if (offersRes.ok) {
      const payload = await offersRes.json();
      const links = Array.isArray(payload.vip_invite_links) && payload.vip_invite_links.length
        ? payload.vip_invite_links.filter(Boolean)
        : (payload.vip_invite_link ? [payload.vip_invite_link] : []);
      if (links.length > 0) {
        const target = links[0];
        res.setHeader('Cache-Control', 'no-store, max-age=0');
        return res.redirect(302, target);
      }
    }
  } catch {
    // fallback para a home da vitrine
  }

  return res.redirect(302, `${origin}/`);
}
