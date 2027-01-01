import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../services/api';
import { Icon } from '../components/Icons';
import GroupDropdown from '../components/GroupDropdown';

function getGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return 'Bom dia';
  if (hour < 18) return 'Boa tarde';
  return 'Boa noite';
}

function formatTodayDate() {
  return new Date().toLocaleDateString('pt-BR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
}

function formatBRL(value) {
  if (value == null) return '—';
  return Number(value).toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  });
}

const STORE_STYLES = {
  mercadolivre: { bg: '#fefce8', fg: '#854d0e', bar: '#eab308', short: 'ML' },
  amazon: { bg: '#fff7ed', fg: '#c2410c', bar: '#ea580c', short: 'AMZ' },
  shopee: { bg: '#fff1f2', fg: '#be123c', bar: '#ee4d2d', short: 'SHP' },
  tiktok: { bg: '#f1f5f9', fg: '#0f172a', bar: '#334155', short: 'TTK' },
  aliexpress: { bg: '#fef2f2', fg: '#b91c1c', bar: '#e62e04', short: 'ALI' },
};

export default function DashboardPage({ onNavigateTab }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [syncingClicks, setSyncingClicks] = useState(false);
  const [publishingShorts, setPublishingShorts] = useState(false);
  const [exportingAssets, setExportingAssets] = useState(false);
  const [exportingStories, setExportingStories] = useState(false);
  const [sendingStories, setSendingStories] = useState(false);
  const [storyTargetGroup, setStoryTargetGroup] = useState('Estudos wilson');
  const [copiedStoryId, setCopiedStoryId] = useState('');
  const [channelFeedback, setChannelFeedback] = useState('');
  const [revenueMonthKey, setRevenueMonthKey] = useState('');
  const [revenueForm, setRevenueForm] = useState({
    revenue_shopee: '',
    revenue_mercadolivre: '',
    revenue_amazon: '',
    revenue_tiktok: '',
    revenue_aliexpress: '',
    revenue_other: '',
  });
  const [savingRevenue, setSavingRevenue] = useState(false);
  const [revenueFeedback, setRevenueFeedback] = useState('');
  const [metaAdsForm, setMetaAdsForm] = useState({
    status: 'Em análise',
    budget_total: '49.99',
    daily_budget: '10.00',
    amount_spent: '0.00',
    impressions: '0',
    reach: '0',
    link_clicks: '0',
    landing_page_views: '0',
    ad1_clicks: '0',
    ad1_spent: '0.00',
    ad2_clicks: '0',
    ad2_spent: '0.00',
    notes: '',
  });
  const [savingMetaAds, setSavingMetaAds] = useState(false);
  const [metaAdsFeedback, setMetaAdsFeedback] = useState('');
  const [editingMetaAds, setEditingMetaAds] = useState(false);
  const [salesReport, setSalesReport] = useState({
    total_orders: 0,
    completed_orders: 0,
    pending_orders: 0,
    total_commission: 0,
    by_origin: [],
    items: [],
    updated_at: '',
    error: '',
  });
  const [loadingSales, setLoadingSales] = useState(false);
  const [activeSection, setActiveSection] = useState(
    () => sessionStorage.getItem('dash_active_section') || 'overview'
  );
  const [cmdOpen, setCmdOpen] = useState(false);
  const [cmdQuery, setCmdQuery] = useState('');
  const [selectedGroupRow, setSelectedGroupRow] = useState(null);
  const [groupChannelFilter, setGroupChannelFilter] = useState('all');
  const [copiedOfferId, setCopiedOfferId] = useState('');
  const [kpiFlash, setKpiFlash] = useState(false);
  const prevTodaySentRef = React.useRef(null);

  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdOpen((prev) => !prev);
      } else if (e.key === 'Escape') {
        setCmdOpen(false);
        setSelectedGroupRow(null);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  const handleCopyOfferLink = async (offer) => {
    if (!offer?.affiliate_url) return;
    try {
      await navigator.clipboard.writeText(offer.affiliate_url);
      setCopiedOfferId(String(offer.id));
      setTimeout(() => setCopiedOfferId(''), 1800);
    } catch {
      setCopiedOfferId('');
    }
  };

  const handleSelectSection = (sectionId) => {
    setActiveSection(sectionId);
    sessionStorage.setItem('dash_active_section', sectionId);
  };

  const loadDashboard = useCallback(async () => {
    try {
      setError('');
      const res = await api.getDashboard();
      setData(res);
      if (res?.meta_ads) {
        const m = res.meta_ads;
        setMetaAdsForm({
          status: m.status || 'Em análise',
          budget_total: String(m.budget_total ?? 49.99),
          daily_budget: String(m.daily_budget ?? 10),
          amount_spent: String(m.amount_spent ?? 0),
          impressions: String(m.impressions ?? 0),
          reach: String(m.reach ?? 0),
          link_clicks: String(m.link_clicks ?? 0),
          landing_page_views: String(m.landing_page_views ?? 0),
          ad1_clicks: String(m.ad1_clicks ?? 0),
          ad1_spent: String(m.ad1_spent ?? 0),
          ad2_clicks: String(m.ad2_clicks ?? 0),
          ad2_spent: String(m.ad2_spent ?? 0),
          notes: m.notes || '',
        });
      }
    } catch (err) {
      setError(err.message || 'Falha ao carregar métricas');
    }
  }, []);

  const handleSyncClicks = async () => {
    setSyncingClicks(true);
    setError('');
    try {
      await api.syncAffiliateClicks();
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao sincronizar cliques oficiais');
    } finally {
      setSyncingClicks(false);
    }
  };

  const handlePublishShorts = async () => {
    setPublishingShorts(true);
    setChannelFeedback('');
    setError('');
    try {
      const res = await api.publishYouTubeShorts();
      if (res.uploaded > 0) {
        setChannelFeedback(`YouTube Shorts: ${res.uploaded} vídeo(s) publicado(s) agora!`);
      } else if (res.reason === 'daily_limit_reached') {
        setChannelFeedback('YouTube Shorts: limite diário já atingido hoje.');
      } else if (res.reason === 'not_configured') {
        setChannelFeedback('YouTube Shorts ainda não conectado.');
      } else {
        setChannelFeedback('Nenhum novo Short pendente para publicar hoje.');
      }
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao publicar YouTube Shorts');
    } finally {
      setPublishingShorts(false);
    }
  };

  const handleExportAssets = async () => {
    setExportingAssets(true);
    setChannelFeedback('');
    setError('');
    try {
      const res = await api.exportSocialAssets();
      setChannelFeedback(`Criativos gerados: ${res.pins_generated || 0} Pins e ${res.videos_generated || 0} Vídeos MP4.`);
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao gerar Pins e Vídeos');
    } finally {
      setExportingAssets(false);
    }
  };

  const handleExportStories = async () => {
    setExportingStories(true);
    setChannelFeedback('');
    setError('');
    try {
      const res = await api.exportWhatsAppStories(6);
      setChannelFeedback(`Stories WhatsApp prontos: ${res.generated || 0} imagem(ns) 1080×1920 geradas!`);
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao gerar Stories do WhatsApp');
    } finally {
      setExportingStories(false);
    }
  };

  const copyTextToClipboard = async (text) => {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch {
      // fallback abaixo
    }
    try {
      const textarea = document.createElement('textarea');
      textarea.value = text;
      textarea.setAttribute('readonly', '');
      textarea.style.position = 'fixed';
      textarea.style.left = '-9999px';
      document.body.appendChild(textarea);
      textarea.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(textarea);
      if (ok) return true;
    } catch {
      // fallback final
    }
    window.prompt('Copie o link da oferta:', text);
    return false;
  };

  const triggerTextDownload = (filename, content) => {
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const buildStoryLinkText = (story) => {
    const lines = [
      story.link || '',
      '',
      `Produto: ${story.title || ''}`,
      `Preço: ${formatBRL(story.price)}`,
    ];
    if (story.coupon) {
      lines.push(`Cupom: ${story.coupon}`);
    }
    lines.push(`Imagem: ${story.filename || ''}`);
    return lines.join('\n');
  };

  const handleCopyStoryLink = async (story) => {
    if (!story?.link) {
      setError('Esta oferta não possui link de afiliado salvo.');
      return;
    }
    const ok = await copyTextToClipboard(story.link);
    const key = story.offer_id || story.filename;
    if (ok) {
      setCopiedStoryId(key);
      setChannelFeedback(`Link copiado: ${story.link}`);
      setTimeout(() => setCopiedStoryId(''), 2500);
    }
  };

  const handleDownloadStoryLinkTxt = (story) => {
    if (!story?.link) {
      setError('Esta oferta não possui link de afiliado salvo.');
      return;
    }
    const baseName = (story.filename || `story_${story.offer_id || 'oferta'}`).replace(/\.png$/i, '');
    triggerTextDownload(`${baseName}_link.txt`, buildStoryLinkText(story));
    setChannelFeedback(`Arquivo ${baseName}_link.txt baixado com o link da oferta.`);
  };

  const handleDownloadAllStoryLinks = () => {
    const items = waStories.items || [];
    if (!items.length) return;
    const content = items
      .map((st, idx) => {
        const header = `=== Story ${String(idx + 1).padStart(2, '0')} (${st.filename || st.offer_id}) ===`;
        return `${header}\n${buildStoryLinkText(st)}`;
      })
      .join('\n\n');
    const dateTag = waStories.date || new Date().toISOString().slice(0, 10);
    triggerTextDownload(`stories_links_${dateTag}.txt`, content);
    setChannelFeedback(`Arquivo stories_links_${dateTag}.txt baixado com ${items.length} link(s).`);
  };

  const handleSendStoriesToGroup = async (offerIds = null) => {
    const group = (storyTargetGroup || '').trim() || 'Estudos wilson';
    setSendingStories(true);
    setChannelFeedback('');
    setError('');
    try {
      const res = await api.sendWhatsAppStories({
        target_group: group,
        ...(offerIds ? { offer_ids: offerIds } : {}),
      });
      setChannelFeedback(
        `Stories enviados para "${res.target_group || group}": ${res.sent_count || 0} enviado(s)${res.failed_count ? `, ${res.failed_count} falha(s)` : ''}!`
      );
    } catch (err) {
      setError(err.message || 'Falha ao enviar Stories para o grupo do WhatsApp');
    } finally {
      setSendingStories(false);
    }
  };

  const handleDownloadStoryWithLink = async (story) => {
    if (story?.image_url) {
      const a = document.createElement('a');
      a.href = story.image_url;
      a.download = story.filename || 'story.png';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
    }
    if (story?.link) {
      const copied = await copyTextToClipboard(story.link);
      const key = story.offer_id || story.filename;
      if (copied) {
        setCopiedStoryId(key);
        setChannelFeedback(`Imagem baixada + Link copiado (${story.link})! Cole na legenda/sticker do Story.`);
        setTimeout(() => setCopiedStoryId(''), 3000);
      }
    }
  };

  const loadSalesReport = useCallback(async (forceRefresh = false) => {
    setLoadingSales(true);
    try {
      const res = await api.getSalesReport(forceRefresh);
      if (res && typeof res === 'object') {
        setSalesReport(res);
      }
    } catch {
      // mantém dados anteriores se houver oscilação momentânea
    } finally {
      setLoadingSales(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
    loadSalesReport(false);
    const timer = setInterval(loadDashboard, 8000);
    return () => clearInterval(timer);
  }, [loadDashboard, loadSalesReport]);

  const currentMonth = data?.current_month || {};
  const botStatus = data?.bot_status || {};
  const telegramStatus = data?.telegram_status || {};
  const windowStatus = data?.window_status || {};
  const clicksSummary = data?.clicks_summary || {};
  const funnelSummary = data?.funnel_summary || {};
  const metrics = data?.metrics || {};
  const groups = data?.groups || {};
  const storeMetrics = data?.store_metrics || [];
  const topOffers24h = data?.top_offers_24h || [];
  const standoutOffers = data?.standout_offers || [];
  const siteAnalysis = data?.site_analysis || {};
  const monthlyHistory = data?.monthly_history || [];
  const currentMonthRow = monthlyHistory.find((r) => r.is_current) || null;
  const currentMonthShopee = Number(currentMonthRow?.revenue_shopee || 0);
  const currentMonthML = Number(currentMonthRow?.revenue_mercadolivre || 0);
  const currentMonthOther = Number(currentMonthRow?.revenue_amazon || 0)
    + Number(currentMonthRow?.revenue_tiktok || 0)
    + Number(currentMonthRow?.revenue_aliexpress || 0)
    + Number(currentMonthRow?.revenue_other || 0);
  const currentMonthRevenue = Number(currentMonthRow?.revenue_total || (currentMonthShopee + currentMonthML + currentMonthOther));
  const totalRevenueAllMonths = monthlyHistory.reduce((acc, r) => acc + (Number(r.revenue_total) || 0), 0);
  const revenueChartRows = [...monthlyHistory].slice(0, 6).reverse();
  const maxRevenueBar = Math.max(1, ...revenueChartRows.map((r) => Number(r.revenue_total) || 0));

  useEffect(() => {
    if (!monthlyHistory.length) return;
    const targetRow = monthlyHistory.find((r) => `${r.year}-${r.month}` === revenueMonthKey)
      || monthlyHistory.find((r) => r.is_current)
      || monthlyHistory[0];
    if (!targetRow) return;
    const key = `${targetRow.year}-${targetRow.month}`;
    if (key !== revenueMonthKey) {
      setRevenueMonthKey(key);
      setRevenueForm({
        revenue_shopee: targetRow.revenue_shopee ? String(targetRow.revenue_shopee) : '',
        revenue_mercadolivre: targetRow.revenue_mercadolivre ? String(targetRow.revenue_mercadolivre) : '',
        revenue_amazon: targetRow.revenue_amazon ? String(targetRow.revenue_amazon) : '',
        revenue_tiktok: targetRow.revenue_tiktok ? String(targetRow.revenue_tiktok) : '',
        revenue_aliexpress: targetRow.revenue_aliexpress ? String(targetRow.revenue_aliexpress) : '',
        revenue_other: targetRow.revenue_other ? String(targetRow.revenue_other) : '',
      });
    }
  }, [monthlyHistory, revenueMonthKey]);

  const handleSelectRevenueMonth = (key) => {
    setRevenueMonthKey(key);
    setRevenueFeedback('');
    const row = monthlyHistory.find((r) => `${r.year}-${r.month}` === key);
    if (row) {
      setRevenueForm({
        revenue_shopee: row.revenue_shopee ? String(row.revenue_shopee) : '',
        revenue_mercadolivre: row.revenue_mercadolivre ? String(row.revenue_mercadolivre) : '',
        revenue_amazon: row.revenue_amazon ? String(row.revenue_amazon) : '',
        revenue_tiktok: row.revenue_tiktok ? String(row.revenue_tiktok) : '',
        revenue_aliexpress: row.revenue_aliexpress ? String(row.revenue_aliexpress) : '',
        revenue_other: row.revenue_other ? String(row.revenue_other) : '',
      });
    }
  };

  const handleSaveRevenue = async (e) => {
    e.preventDefault();
    const [yr, mo] = (revenueMonthKey || '').split('-').map(Number);
    setSavingRevenue(true);
    setRevenueFeedback('');
    setError('');
    try {
      const res = await api.saveMonthlyRevenue({
        year: yr || currentMonth.year,
        month: mo || currentMonth.month,
        ...revenueForm,
      });
      setRevenueFeedback(`Comissões de ${res.month_label} salvas: ${formatBRL(res.revenue_total)}`);
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao salvar comissões do mês');
    } finally {
      setSavingRevenue(false);
    }
  };

  const handleSaveMetaAds = async (e) => {
    e.preventDefault();
    setSavingMetaAds(true);
    setMetaAdsFeedback('');
    setError('');
    try {
      await api.saveMetaAdsMetrics(metaAdsForm);
      setMetaAdsFeedback('Resultados do Meta Ads atualizados!');
      setEditingMetaAds(false);
      await loadDashboard();
    } catch (err) {
      setError(err.message || 'Falha ao salvar métricas do Meta Ads');
    } finally {
      setSavingMetaAds(false);
    }
  };

  const metaAds = data?.meta_ads || {};
  const postsByGroup = data?.posts_by_group || [];
  const growthChannels = data?.growth_channels || {};
  const ytShorts = growthChannels.youtube_shorts || {};
  const pinterest = growthChannels.pinterest || {};
  const waStories = growthChannels.whatsapp_stories || {};
  const vipVerticals = growthChannels.vip_micro_verticals || {};
  const phase3 = growthChannels.phase3 || {};
  const vipMemberEvents = data?.vip_member_events || [];
  const vipPollPrefs = data?.vip_poll_preferences || {};
  const maxGroupPosts = Math.max(1, ...postsByGroup.map((item) => item.total_success || 0));
  const hasTiktokHistory = monthlyHistory.some((row) => (row.sent_tiktok || 0) > 0);

  const dailyLimit = botStatus.daily_limit || 100;
  const offersToday = botStatus.offers_published_today ?? 0;
  const dailyPct = Math.min(100, Math.round((offersToday / Math.max(1, dailyLimit)) * 100));

  const vipSentToday = funnelSummary.vip_sent_today ?? 0;
  const vipLimit = funnelSummary.vip_daily_limit ?? 12;
  const vipPct = Math.min(100, Math.round((vipSentToday / Math.max(1, vipLimit)) * 100));

  const isOnline = Boolean(botStatus.running && botStatus.chrome_connected);
  useEffect(() => {
    const curSent = botStatus.today_sent ?? 0;
    if (prevTodaySentRef.current !== null && curSent > prevTodaySentRef.current) {
      setKpiFlash(true);
      const t = setTimeout(() => setKpiFlash(false), 750);
      prevTodaySentRef.current = curSent;
      return () => clearTimeout(t);
    }
    prevTodaySentRef.current = curSent;
  }, [botStatus.today_sent]);

  const filteredPostsByGroup = postsByGroup.filter((row) => {
    const isTg = row.channel === 'telegram' || String(row.group_name || '').startsWith('[Telegram]');
    if (groupChannelFilter === 'telegram') return isTg;
    if (groupChannelFilter === 'whatsapp') return !isTg;
    if (groupChannelFilter === 'attention') return (row.today_success || 0) === 0 || (row.total_failed || 0) > 10;
    return true;
  });
  const activeGrowthCount = [
    ytShorts.connected,
    pinterest.connected,
    phase3.meta_pixel_active,
    phase3.low_ticket_enabled && Boolean(phase3.low_ticket_title),
  ].filter(Boolean).length;
  const totalConfiguredGroups = (groups.sources || []).length + (groups.destinations || []).length;

  const dashboardSections = [
    { id: 'overview', label: 'Resumo' },
    { id: 'sales', label: 'Vendas & Origem', badge: salesReport.total_orders || null },
    { id: 'channels', label: 'Canais & Escala', badge: `${activeGrowthCount}/4` },
    { id: 'vip', label: 'VIP & Grupos', badge: totalConfiguredGroups || null },
    { id: 'history', label: 'Ofertas & Histórico', badge: topOffers24h.length || null },
  ];

  return (
    <div style={{ paddingBottom: '2.5rem' }}>
      {/* Hero Executive Command Banner */}
      <section className="dash-hero-banner" aria-label="Resumo executivo">
        <div className="dash-hero-left">
          <div className="dash-hero-pills">
            <span className={`dash-hero-status-pill ${isOnline ? 'is-online' : 'is-offline'}`}>
              <span className="dash-hero-status-dot" />
              {isOnline ? 'Monitor ativo' : 'Monitor offline'}
            </span>
            {currentMonth.label && (
              <span className="dash-hero-month-pill">
                Mês vigente: {currentMonth.label}
              </span>
            )}
          </div>
          <h1 className="dash-hero-title">
            {getGreeting()}, Wilson
          </h1>
          <p className="dash-hero-sub">
            {formatTodayDate()} · Painel de comando multi-canal (WhatsApp, Telegram, Vitrine & Shorts)
          </p>
        </div>

        <div className="dash-hero-actions">
          <button
            type="button"
            className="cmdk-trigger-btn on-dark"
            onClick={() => { setCmdQuery(''); setCmdOpen(true); }}
            title="Abrir busca rápida (Ctrl+K)"
          >
            <Icon name="search" size={14} color="#94a3b8" />
            <span>Buscar grupo ou ação...</span>
            <kbd className="cmdk-kbd">Ctrl K</kbd>
          </button>
          <div className="dash-hero-btn-row">
            {funnelSummary.vitrine_url && (
              <a
                href={funnelSummary.vitrine_url}
                target="_blank"
                rel="noopener noreferrer"
                className="dash-hero-btn-ghost"
              >
                <Icon name="external" size={14} color="#e2e8f0" />
                Vitrine Pública
              </a>
            )}
            <button
              type="button"
              className="dash-hero-btn-ghost"
              onClick={handleSyncClicks}
              disabled={syncingClicks}
            >
              <Icon name="refresh" size={14} color="#e2e8f0" />
              {syncingClicks ? 'Sincronizando...' : 'Sincronizar Cliques'}
            </button>
            <button
              type="button"
              className="dash-hero-btn-primary"
              onClick={() => onNavigateTab && onNavigateTab('automation')}
            >
              <Icon name="plus" size={15} color="#064e3b" />
              Disparar oferta
            </button>
          </div>
        </div>
      </section>

      {!isOnline && data && (
        <div className="dash-action-alert" role="status">
          <div>
            <strong>Monitor em pausa ou Chrome 9222 desconectado.</strong>{' '}
            <span>Confira se a janela do WhatsApp Web está aberta para retomar os disparos automáticos.</span>
          </div>
          <button
            type="button"
            className="ripply-btn-outline"
            onClick={() => handleSelectSection('channels')}
          >
            Ver canais →
          </button>
        </div>
      )}

      {error && (
        <div style={{ padding: '0.75rem 1rem', marginBottom: '1rem', background: '#fef2f2', color: '#b91c1c', borderRadius: '10px', border: '1px solid #fecaca', fontSize: '0.82rem' }}>
          Erro ao atualizar dados: {error}
        </div>
      )}

      {/* 4 KPIs Executivos em Bento Grid */}
      <div className="dash-kpi-grid-4">
        <div
          className="dash-kpi-card dash-kpi-accent is-clickable"
          style={{ '--kpi-accent': '#10b981' }}
          onClick={() => handleSelectSection('vip')}
        >
          <div className="dash-kpi-head">
            <div className="dash-kpi-label">Grupo VIP · Inscritos</div>
            <div className="dash-kpi-icon" style={{ background: '#ecfdf5', color: '#059669' }}>
              <Icon name="users" size={16} />
            </div>
          </div>
          <div className="dash-kpi-value" style={{ color: '#047857' }}>
            {funnelSummary.vip_members_count ?? '—'}
          </div>
          <div className="dash-kpi-sub">
            {funnelSummary.vip_members_count != null
              ? (
                  <span>
                    <strong style={{ color: '#059669' }}>+{funnelSummary.vip_total_joins ?? 0}</strong> entraram ·{' '}
                    <strong style={{ color: (funnelSummary.vip_total_leaves ?? 0) > 0 ? '#dc2626' : '#64748b' }}>
                      -{funnelSummary.vip_total_leaves ?? 0}
                    </strong> saíram
                  </span>
                )
              : 'Aguardando leitura do WhatsApp'}
          </div>
        </div>

        <div
          className={`dash-kpi-card dash-kpi-accent is-clickable ${kpiFlash ? 'is-flashing' : ''}`}
          style={{ '--kpi-accent': '#2563eb' }}
          onClick={() => onNavigateTab && onNavigateTab('publications')}
        >
          <div className="dash-kpi-head">
            <div className="dash-kpi-label">Disparos Hoje</div>
            <div className="dash-kpi-icon" style={{ background: '#eff6ff', color: '#2563eb' }}>
              <Icon name="whatsapp" size={16} />
            </div>
          </div>
          <div className="dash-kpi-value">{botStatus.today_sent ?? 0}</div>
          <div className="dash-kpi-sub" style={{ color: '#475569', fontWeight: 500 }}>
            {Math.max(0, (botStatus.today_sent ?? 0) - (telegramStatus.sent_today ?? 0))} WhatsApp ·{' '}
            <strong style={{ color: '#0284c7' }}>{telegramStatus.sent_today ?? 0} TG</strong> ·{' '}
            <strong style={{ color: '#dc2626' }}>{ytShorts.uploaded_today ?? 0} YT</strong>
          </div>
        </div>

        <div
          className="dash-kpi-card dash-kpi-accent is-clickable"
          style={{ '--kpi-accent': '#7c3aed' }}
          onClick={() => handleSelectSection('sales')}
        >
          <div className="dash-kpi-head">
            <div className="dash-kpi-label">Comissões · Total Mês</div>
            <div className="dash-kpi-icon" style={{ background: '#f5f3ff', color: '#7c3aed' }}>
              <Icon name="trendingUp" size={16} />
            </div>
          </div>
          <div className="dash-kpi-value" style={{ color: '#047857' }}>
            {formatBRL(currentMonthRevenue)}
          </div>
          <div className="dash-kpi-sub" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', alignItems: 'center' }}>
            <span>Shopee <strong style={{ color: '#be123c' }}>{formatBRL(currentMonthShopee)}</strong></span>
            <span>·</span>
            <span>ML <strong style={{ color: '#a16207' }}>{formatBRL(currentMonthML)}</strong></span>
            {currentMonthOther > 0 && (
              <>
                <span>·</span>
                <span>Outras <strong>{formatBRL(currentMonthOther)}</strong></span>
              </>
            )}
          </div>
        </div>

        <div
          className="dash-kpi-card dash-kpi-accent is-clickable"
          style={{ '--kpi-accent': '#f59e0b' }}
          onClick={() => handleSelectSection('channels')}
        >
          <div className="dash-kpi-head">
            <div className="dash-kpi-label">Canais & Fila</div>
            <div className="dash-kpi-icon" style={{ background: '#fffbeb', color: '#d97706' }}>
              <Icon name="zap" size={16} />
            </div>
          </div>
          <div className="dash-kpi-value">{activeGrowthCount}/4</div>
          <div className="dash-kpi-sub">
            {metrics.pending_offers || 0} na fila · {ytShorts.connected ? 'YT OK' : 'YT off'} · {phase3.meta_pixel_active ? 'Pixel OK' : 'Pixel off'}
          </div>
        </div>
      </div>

      {/* Barra Segmentada do Dashboard */}
      <nav className="dash-segment-bar" aria-label="Seções do Dashboard">
        {dashboardSections.map((sec) => (
          <button
            key={sec.id}
            type="button"
            className={`dash-segment-btn ${activeSection === sec.id ? 'is-active' : ''}`}
            onClick={() => handleSelectSection(sec.id)}
          >
            <span>{sec.label}</span>
            {sec.badge != null && (
              <span className="dash-segment-badge">{sec.badge}</span>
            )}
          </button>
        ))}
      </nav>

      {/* ================= ABA: VENDAS & ORIGEM ================= */}
      {activeSection === 'sales' && (
        <div className="dash-section-panel" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="ripply-card">
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.65rem', marginBottom: '1rem' }}>
              <div>
                <h2 style={{ margin: 0, fontSize: '1rem', fontWeight: 800, color: '#0f172a' }}>
                  Vendas Realizadas & Onde Aconteceram
                </h2>
                <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: '0.18rem' }}>
                  Todas as lojas (Shopee Open API + Mercado Livre Afiliados) com produto vendido, comissão e origem
                  {salesReport.updated_at ? ` · Atualizado em ${salesReport.updated_at}` : ''}
                </div>
              </div>
              <button
                type="button"
                className="ripply-btn-dark"
                style={{ fontSize: '0.76rem', padding: '0.42rem 0.9rem' }}
                disabled={loadingSales}
                onClick={async () => { await loadSalesReport(true); await loadDashboard(); }}
              >
                {loadingSales ? 'Atualizando...' : 'Atualizar vendas agora'}
              </button>
            </div>

            {salesReport.error && (
              <div style={{ marginBottom: '0.9rem', padding: '0.65rem 0.85rem', borderRadius: '10px', background: '#fef2f2', color: '#b91c1c', fontSize: '0.78rem' }}>
                {salesReport.error}
              </div>
            )}

            {/* KPIs de Vendas e Comissões Separadas por Loja */}
            {(() => {
              const shopeeVal = Number(salesReport.shopee_commission ?? salesReport.commissions_summary?.shopee ?? currentMonthShopee ?? 0);
              const mlVal = Number(salesReport.mercadolivre_commission ?? salesReport.commissions_summary?.mercadolivre ?? currentMonthML ?? 0);
              const otherVal = Number(salesReport.commissions_summary?.amazon ?? 0)
                + Number(salesReport.commissions_summary?.tiktok ?? 0)
                + Number(salesReport.commissions_summary?.other ?? 0)
                || currentMonthOther;
              const totalVal = shopeeVal + mlVal + otherVal;
              const shopeeOrders = Number(salesReport.shopee_orders ?? 0);
              const mlOrders = Number(salesReport.mercadolivre_orders ?? 0);
              return (
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(175px, 1fr))', gap: '0.75rem', marginBottom: '1.1rem' }}>
                  <div style={{ padding: '0.9rem', borderRadius: '14px', background: '#fff1f2', border: '1px solid #fecdd3' }}>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: '#9f1239' }}>Comissão Shopee ({salesReport.days || 60}d)</div>
                    <div style={{ fontSize: '1.45rem', fontWeight: 800, color: '#be123c', marginTop: '0.2rem', fontVariantNumeric: 'tabular-nums' }}>
                      {formatBRL(shopeeVal)}
                    </div>
                    <div style={{ fontSize: '0.7rem', color: '#e11d48', marginTop: '0.15rem' }}>
                      {shopeeOrders} pedido(s) · Shopee Open API
                    </div>
                  </div>
                  <div style={{ padding: '0.9rem', borderRadius: '14px', background: '#fefce8', border: '1px solid #fde047' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.3rem' }}>
                      <span style={{ fontSize: '0.72rem', fontWeight: 700, color: '#854d0e' }}>Comissão Mercado Livre</span>
                      <button
                        type="button"
                        onClick={() => handleSelectSection('history')}
                        style={{ fontSize: '0.68rem', fontWeight: 700, color: '#a16207', textDecoration: 'underline' }}
                      >
                        Editar
                      </button>
                    </div>
                    <div style={{ fontSize: '1.45rem', fontWeight: 800, color: '#a16207', marginTop: '0.2rem', fontVariantNumeric: 'tabular-nums' }}>
                      {formatBRL(mlVal)}
                    </div>
                    <div style={{ fontSize: '0.7rem', color: '#a16207', marginTop: '0.15rem' }}>
                      {mlOrders} pedido(s) · Painel Afiliados ML
                    </div>
                  </div>
                  <div style={{ padding: '0.9rem', borderRadius: '14px', background: '#ecfdf5', border: '1px solid #6ee7b7' }}>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: '#065f46' }}>Total de Comissões ({salesReport.days || 60}d)</div>
                    <div style={{ fontSize: '1.45rem', fontWeight: 800, color: '#047857', marginTop: '0.2rem', fontVariantNumeric: 'tabular-nums' }}>
                      {formatBRL(totalVal)}
                    </div>
                    <div style={{ fontSize: '0.7rem', color: '#059669', marginTop: '0.15rem' }}>
                      {salesReport.total_orders || (shopeeOrders + mlOrders)} pedido(s) ({salesReport.completed_orders || 0} concl. · {salesReport.pending_orders || 0} pend.)
                    </div>
                  </div>
                  <div style={{ padding: '0.9rem', borderRadius: '14px', background: '#f8fafc', border: '1px solid #e2e8f0' }}>
                    <div style={{ fontSize: '0.72rem', fontWeight: 700, color: '#475569' }}>Principal Origem</div>
                    <div style={{ fontSize: '0.95rem', fontWeight: 800, color: '#0f172a', marginTop: '0.35rem' }}>
                      {(salesReport.by_origin || [])[0]?.origin || 'Aguardando vendas'}
                    </div>
                    <div style={{ fontSize: '0.7rem', color: '#64748b', marginTop: '0.15rem' }}>
                      {(salesReport.by_origin || [])[0]
                        ? `${salesReport.by_origin[0].orders} venda(s) · ${formatBRL(salesReport.by_origin[0].commission)}`
                        : 'Rastreamento por grupo ativo'}
                    </div>
                  </div>
                </div>
              );
            })()}

            {/* Resumo por Origem / Grupo */}
            {(salesReport.by_origin || []).length > 0 && (
              <div style={{ marginBottom: '1.1rem' }}>
                <div style={{ fontSize: '0.78rem', fontWeight: 800, color: '#0f172a', marginBottom: '0.5rem' }}>
                  Vendas por Origem / Grupo
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem' }}>
                  {(salesReport.by_origin || []).map((orig) => (
                    <div
                      key={orig.origin}
                      style={{
                        padding: '0.5rem 0.8rem',
                        borderRadius: '10px',
                        border: '1px solid #e2e8f0',
                        background: '#ffffff',
                        display: 'flex',
                        alignItems: 'center',
                        gap: '0.6rem',
                        fontSize: '0.76rem',
                      }}
                    >
                      <span style={{ fontWeight: 700, color: '#0f172a' }}>{orig.origin}</span>
                      <span style={{ padding: '0.12rem 0.45rem', borderRadius: '999px', background: '#dbeafe', color: '#1d4ed8', fontWeight: 700, fontSize: '0.7rem' }}>
                        {orig.orders} {orig.orders === 1 ? 'venda' : 'vendas'}
                      </span>
                      <span style={{ fontWeight: 800, color: '#047857' }}>{formatBRL(orig.commission)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Tabela Detalhada de Vendas */}
            {!(salesReport.items || []).length ? (
              <p style={{ margin: 0, fontSize: '0.82rem', color: '#64748b' }}>
                Nenhuma venda registrada nos últimos 60 dias ainda.
              </p>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.78rem' }}>
                  <thead>
                    <tr style={{ borderBottom: '2px solid #e2e8f0', textAlign: 'left', color: '#475569' }}>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Data</th>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Produto Vendido</th>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Onde Foi Realizada</th>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Valor Pedido</th>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Comissão</th>
                      <th style={{ padding: '0.55rem 0.5rem' }}>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(salesReport.items || []).map((sale) => (
                      <tr key={sale.conversion_id} style={{ borderBottom: '1px solid #f1f5f9' }}>
                        <td style={{ padding: '0.6rem 0.5rem', whiteSpace: 'nowrap', color: '#475569' }}>
                          {sale.date}
                        </td>
                        <td style={{ padding: '0.6rem 0.5rem', fontWeight: 600, color: '#0f172a', maxWidth: '320px' }}>
                          <div>{sale.product_name}</div>
                          <div style={{ marginTop: '0.2rem' }}>
                            <span style={{
                              display: 'inline-block',
                              fontSize: '0.66rem',
                              fontWeight: 800,
                              padding: '0.1rem 0.45rem',
                              borderRadius: '5px',
                              background: sale.store === 'Mercado Livre' ? '#fefce8' : (sale.store === 'Amazon' ? '#fff7ed' : '#fff1f2'),
                              color: sale.store === 'Mercado Livre' ? '#854d0e' : (sale.store === 'Amazon' ? '#c2410c' : '#be123c'),
                            }}>
                              {sale.store}
                            </span>
                          </div>
                        </td>
                        <td style={{ padding: '0.6rem 0.5rem' }}>
                          <span style={{
                            display: 'inline-block',
                            padding: '0.16rem 0.5rem',
                            borderRadius: '999px',
                            background: sale.origin_channel === 'WhatsApp' ? '#dcfce7' : '#e0e7ff',
                            color: sale.origin_channel === 'WhatsApp' ? '#166534' : '#3730a3',
                            fontWeight: 700,
                            fontSize: '0.7rem',
                            marginRight: '0.35rem',
                          }}>
                            {sale.origin_channel}
                          </span>
                          <span style={{ fontWeight: 600, color: '#334155', fontSize: '0.74rem' }}>
                            {sale.origin_group}
                          </span>
                        </td>
                        <td style={{ padding: '0.6rem 0.5rem', whiteSpace: 'nowrap', color: '#334155' }}>
                          {formatBRL(sale.order_value)}
                        </td>
                        <td style={{ padding: '0.6rem 0.5rem', whiteSpace: 'nowrap', fontWeight: 800, color: '#047857' }}>
                          {formatBRL(sale.commission)}
                        </td>
                        <td style={{ padding: '0.6rem 0.5rem', whiteSpace: 'nowrap' }}>
                          <span style={{
                            padding: '0.15rem 0.5rem',
                            borderRadius: '999px',
                            fontSize: '0.69rem',
                            fontWeight: 700,
                            background: sale.status === 'Concluída' ? '#dcfce7' : '#fef3c7',
                            color: sale.status === 'Concluída' ? '#166534' : '#92400e',
                          }}>
                            {sale.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ================= ABA 1: RESUMO ================= */}
      {activeSection === 'overview' && (
        <div className="dash-section-panel">
      {/* Destaque: Ofertas Mais Gritantes do Mês */}
      {standoutOffers.length > 0 && (
        <div
          className="ripply-card"
          style={{
            marginBottom: '1rem',
            background: 'linear-gradient(135deg, #fffbeb 0%, #ffffff 55%, #ecfdf5 100%)',
            border: '1px solid #fde68a',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem', flexWrap: 'wrap', gap: '0.5rem' }}>
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                <h2 style={{ margin: 0, fontSize: '0.98rem', fontWeight: 800, color: '#0f172a' }}>
                  Ofertas Mais Gritantes · {currentMonth.label || 'Mês Vigente'}
                </h2>
                <span style={{
                  fontSize: '0.68rem',
                  fontWeight: 700,
                  padding: '0.16rem 0.5rem',
                  borderRadius: '999px',
                  background: '#dc2626',
                  color: '#ffffff',
                }}>
                  ANÁLISE DO GARIMPO
                </span>
              </div>
              <span style={{ fontSize: '0.75rem', color: '#475569' }}>
                Destaques com maior desconto e economia real entre {siteAnalysis.total_offers_analyzed || 0} ofertas analisadas no site
                {siteAnalysis.avg_discount_pct > 0 ? ` (média do site: ${siteAnalysis.avg_discount_pct}% OFF)` : ''}
              </span>
            </div>
            {funnelSummary.vitrine_url && (
              <a
                href={funnelSummary.vitrine_url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ fontSize: '0.78rem', fontWeight: 700, color: '#047857' }}
              >
                Abrir página do Garimpo →
              </a>
            )}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: '0.8rem' }}>
            {standoutOffers.map((offer, idx) => {
              const st = STORE_STYLES[offer.store] || STORE_STYLES.mercadolivre;
              const isHero = idx === 0;
              return (
                <div
                  key={offer.id}
                  style={{
                    background: '#ffffff',
                    borderRadius: '12px',
                    border: isHero ? '1.5px solid #f59e0b' : '1px solid #e2e8f0',
                    padding: '0.85rem',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '0.55rem',
                    boxShadow: isHero ? '0 6px 18px rgba(245, 158, 11, 0.12)' : '0 1px 2px rgba(15, 23, 42, 0.04)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.4rem' }}>
                    <span style={{
                      fontSize: '0.65rem',
                      fontWeight: 800,
                      padding: '0.16rem 0.48rem',
                      borderRadius: '6px',
                      background: isHero ? '#fef3c7' : '#f1f5f9',
                      color: isHero ? '#b45309' : '#334155',
                      letterSpacing: '0.02em',
                    }}>
                      {offer.highlight_badge || 'DESTAQUE'}
                    </span>
                    <span style={{
                      fontSize: '0.68rem',
                      fontWeight: 700,
                      padding: '0.14rem 0.45rem',
                      borderRadius: '5px',
                      background: st.bg,
                      color: st.fg,
                    }}>
                      {offer.store_label}
                    </span>
                  </div>

                  <div style={{ display: 'flex', gap: '0.65rem', alignItems: 'center' }}>
                    {offer.thumbnail ? (
                      <img
                        src={offer.thumbnail}
                        alt=""
                        style={{ width: '54px', height: '54px', borderRadius: '8px', objectFit: 'contain', background: '#ffffff', border: '1px solid #e2e8f0', padding: '2px', flexShrink: 0 }}
                      />
                    ) : (
                      <div style={{ width: '54px', height: '54px', borderRadius: '8px', background: '#f1f5f9', flexShrink: 0 }} />
                    )}
                    <div style={{ minWidth: 0, flex: 1 }}>
                      <div style={{
                        fontSize: '0.82rem',
                        fontWeight: 700,
                        color: '#0f172a',
                        display: '-webkit-box',
                        WebkitLineClamp: 2,
                        WebkitBoxOrient: 'vertical',
                        overflow: 'hidden',
                        lineHeight: 1.3,
                      }}>
                        {offer.title}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'baseline', gap: '0.4rem', marginTop: '0.28rem', flexWrap: 'wrap', fontVariantNumeric: 'tabular-nums' }}>
                        <span style={{ fontSize: '1.05rem', fontWeight: 800, color: '#0f172a' }}>
                          {formatBRL(offer.price)}
                        </span>
                        {offer.original_price && offer.original_price > offer.price && (
                          <span style={{ fontSize: '0.73rem', color: '#94a3b8', textDecoration: 'line-through' }}>
                            {formatBRL(offer.original_price)}
                          </span>
                        )}
                        {offer.discount_pct > 0 && (
                          <span style={{
                            fontSize: '0.72rem',
                            fontWeight: 800,
                            color: '#ffffff',
                            background: '#dc2626',
                            padding: '0.06rem 0.36rem',
                            borderRadius: '4px',
                          }}>
                            -{offer.discount_pct}%
                          </span>
                        )}
                      </div>
                    </div>
                  </div>

                  <div style={{
                    fontSize: '0.73rem',
                    fontWeight: 600,
                    color: '#047857',
                    background: '#ecfdf5',
                    padding: '0.35rem 0.55rem',
                    borderRadius: '8px',
                  }}>
                    {offer.highlight_reason}
                  </div>

                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 'auto', gap: '0.5rem', fontSize: '0.72rem', color: '#64748b' }}>
                    <span>{offer.deliveries_count} envio(s)</span>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem' }}>
                      {offer.affiliate_url && (
                        <>
                          <button
                            type="button"
                            className={`dash-copy-btn ${copiedOfferId === String(offer.id) ? 'is-copied' : ''}`}
                            onClick={() => handleCopyOfferLink(offer)}
                          >
                            {copiedOfferId === String(offer.id) ? '✓ Copiado' : 'Copiar link'}
                          </button>
                          <a
                            href={offer.affiliate_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            style={{ fontWeight: 700, color: '#0f172a' }}
                          >
                            Abrir →
                          </a>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Meio: Canais & Lojas + Cotas & Funil */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 380px), 1fr))', gap: '1rem', marginBottom: '1rem' }}>
        {/* Canais e Lojas */}
        <div className="ripply-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.65rem' }}>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Canais e Lojas
            </h2>
            <button
              type="button"
              onClick={() => onNavigateTab && onNavigateTab('automation')}
              style={{ fontSize: '0.78rem', fontWeight: 600, color: '#64748b' }}
            >
              Gerenciar →
            </button>
          </div>

          <div>
            {/* WhatsApp Monitor */}
            <div className="dash-list-row">
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <span style={{
                  width: '32px',
                  height: '32px',
                  borderRadius: '8px',
                  background: '#ecfdf5',
                  color: '#059669',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}>
                  <Icon name="whatsapp" size={16} color="#059669" />
                </span>
                <div>
                  <div style={{ fontSize: '0.85rem', fontWeight: 600, color: '#0f172a' }}>WhatsApp Web</div>
                  <div style={{ fontSize: '0.74rem', color: '#64748b' }}>
                    Chrome 9222 {botStatus.chrome_connected ? 'conectado' : 'desconectado'}
                  </div>
                </div>
              </div>
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.74rem', fontWeight: 600, color: isOnline ? '#059669' : '#dc2626' }}>
                <span style={{ width: '6px', height: '6px', borderRadius: '999px', background: isOnline ? '#10b981' : '#ef4444' }} />
                {isOnline ? 'Online' : 'Offline'}
              </span>
            </div>

            {/* Telegram (Telethon) */}
            <div className="dash-list-row">
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                <span style={{
                  width: '32px',
                  height: '32px',
                  borderRadius: '8px',
                  background: '#e0f2fe',
                  color: '#0284c7',
                  fontSize: '0.7rem',
                  fontWeight: 800,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}>
                  TG
                </span>
                <div>
                  <div style={{ fontSize: '0.85rem', fontWeight: 600, color: '#0f172a' }}>Telegram (Telethon)</div>
                  <div style={{ fontSize: '0.74rem', color: '#64748b', fontVariantNumeric: 'tabular-nums' }}>
                    {telegramStatus.sent_today ?? 0} envios hoje · {telegramStatus.sent_month ?? 0} no mês · {telegramStatus.groups_count ?? 0} grupos
                  </div>
                </div>
              </div>
              <span style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '0.35rem',
                fontSize: '0.74rem',
                fontWeight: 600,
                color: telegramStatus.session_ready ? '#0284c7' : '#d97706',
              }}>
                <span style={{
                  width: '6px',
                  height: '6px',
                  borderRadius: '999px',
                  background: telegramStatus.session_ready ? '#0ea5e9' : '#f59e0b',
                }} />
                {telegramStatus.session_ready
                  ? 'Conectado'
                  : (telegramStatus.configured ? 'Fazer login' : 'Falta API Hash')}
              </span>
            </div>

            {/* Lojas */}
            {storeMetrics.map((item) => {
              const st = STORE_STYLES[item.store] || STORE_STYLES.mercadolivre;
              const isActive = Boolean(item.enabled);
              return (
                <div key={item.store} className="dash-list-row" style={{ opacity: isActive ? 1 : 0.6 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <span style={{
                      width: '32px',
                      height: '32px',
                      borderRadius: '8px',
                      background: st.bg,
                      color: st.fg,
                      fontSize: '0.68rem',
                      fontWeight: 700,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      flexShrink: 0,
                    }}>
                      {st.short}
                    </span>
                    <div>
                      <div style={{ fontSize: '0.85rem', fontWeight: 600, color: '#0f172a' }}>{item.label}</div>
                      <div style={{ fontSize: '0.74rem', color: '#64748b', fontVariantNumeric: 'tabular-nums' }}>
                        {item.clicks_month ?? 0} cliques · {item.deliveries_today} envios hoje
                      </div>
                    </div>
                  </div>
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.74rem', fontWeight: 600, color: isActive ? '#059669' : '#94a3b8' }}>
                    <span style={{ width: '6px', height: '6px', borderRadius: '999px', background: isActive ? '#10b981' : '#cbd5e1' }} />
                    {isActive ? 'Ativo' : 'Pausado'}
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        {/* Cotas e Funil Hoje */}
        <div className="ripply-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.95rem', gap: '0.5rem', flexWrap: 'wrap' }}>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Cotas e Funil Hoje
            </h2>
            {windowStatus.enabled && (
              <span style={{
                fontSize: '0.72rem',
                fontWeight: 600,
                padding: '0.2rem 0.55rem',
                borderRadius: '999px',
                background: windowStatus.can_publish ? '#ecfdf5' : '#f8fafc',
                color: windowStatus.can_publish ? '#047857' : '#64748b',
                border: `1px solid ${windowStatus.can_publish ? '#d1fae5' : '#e2e8f0'}`,
              }}>
                {windowStatus.window_label
                  ? `Janela ${windowStatus.window_label} (${windowStatus.window_sent}/${windowStatus.window_limit})`
                  : `Próxima às ${windowStatus.next_window_label || '08:00'}`}
              </span>
            )}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
            {/* Teto Diário Geral */}
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: '0.35rem' }}>
                <span style={{ fontWeight: 600, color: '#334155' }}>Teto Diário de Ofertas</span>
                <span style={{ fontWeight: 700, color: '#0f172a', fontVariantNumeric: 'tabular-nums' }}>{offersToday}/{dailyLimit}</span>
              </div>
              <div className="ripply-progress-track">
                <div className="ripply-progress-fill" style={{ width: `${dailyPct}%`, background: '#0f172a' }} />
              </div>
            </div>

            {/* VIP Garimpo de Ofertas */}
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: '0.35rem' }}>
                <span style={{ fontWeight: 600, color: '#334155' }}>
                  VIP {funnelSummary.vip_group_name || 'Garimpo de Ofertas'}
                </span>
                <span style={{ fontWeight: 700, color: '#047857', fontVariantNumeric: 'tabular-nums' }}>
                  {vipSentToday}/{vipLimit}
                </span>
              </div>
              <div className="ripply-progress-track">
                <div className="ripply-progress-fill" style={{ width: `${vipPct}%`, background: '#10b981' }} />
              </div>
            </div>

            {/* Barras das Lojas Ativas */}
            {storeMetrics.filter((item) => item.enabled).map((item) => {
              const st = STORE_STYLES[item.store] || STORE_STYLES.mercadolivre;
              const quota = item.daily_quota || 10;
              const used = item.offers_published_today ?? 0;
              const pct = Math.min(100, Math.round((used / Math.max(1, quota)) * 100));
              return (
                <div key={item.store}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', marginBottom: '0.35rem' }}>
                    <span style={{ color: '#475569', fontWeight: 500 }}>
                      {item.label}{' '}
                      <span style={{ color: '#94a3b8', fontSize: '0.73rem' }}>({item.affiliates_generated} links)</span>
                    </span>
                    <span style={{ fontWeight: 700, color: '#0f172a', fontVariantNumeric: 'tabular-nums' }}>{used}/{quota}</span>
                  </div>
                  <div className="ripply-progress-track">
                    <div className="ripply-progress-fill" style={{ width: `${pct}%`, background: st.bar }} />
                  </div>
                </div>
              );
            })}

            {/* Mini-stats limpos (sem emojis) */}
            <div className="dash-mini-stats">
              <div className="dash-mini-stat">
                <span className="dash-mini-stat-label">Membros VIP</span>
                <span className="dash-mini-stat-value">
                  {funnelSummary.vip_members_count ?? '—'}
                  {funnelSummary.vip_members_joined_today > 0 && (
                    <span style={{ fontSize: '0.72rem', fontWeight: 600, color: '#059669', marginLeft: '0.3rem' }}>
                      +{funnelSummary.vip_members_joined_today} hoje
                    </span>
                  )}
                </span>
              </div>
              <div className="dash-mini-stat">
                <span className="dash-mini-stat-label">Ofertas Isca hoje</span>
                <span className="dash-mini-stat-value">{funnelSummary.bait_sent_today ?? 0}</span>
              </div>
              <div className="dash-mini-stat">
                <span className="dash-mini-stat-label">Entregas no mês</span>
                <span className="dash-mini-stat-value" style={{ color: '#059669' }}>{metrics.deliveries_success || 0}</span>
              </div>
              <div className="dash-mini-stat">
                <span className="dash-mini-stat-label">Falhas no mês</span>
                <span className="dash-mini-stat-value" style={{ color: (metrics.deliveries_failed || 0) > 0 ? '#dc2626' : '#64748b' }}>
                  {metrics.deliveries_failed || 0}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>
        </div>
      )}

      {/* ================= ABA 4: OFERTAS & HISTÓRICO ================= */}
      {activeSection === 'history' && (
        <div className="dash-section-panel">
        {/* Top Ofertas 24h */}
        <div className="ripply-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.8rem' }}>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Top ofertas · últimas 24h
            </h2>
            <button
              type="button"
              onClick={() => onNavigateTab && onNavigateTab('automation')}
              style={{ fontSize: '0.78rem', fontWeight: 600, color: '#64748b' }}
            >
              Ver todas →
            </button>
          </div>

          {!topOffers24h.length ? (
            <p style={{ color: '#64748b', fontSize: '0.82rem', margin: 0 }}>
              Nenhuma oferta publicada nas últimas 24 horas.
            </p>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem' }}>
              {topOffers24h.map((offer, idx) => {
                const st = STORE_STYLES[offer.store] || STORE_STYLES.mercadolivre;
                return (
                  <div key={offer.id} className="dash-offer-row">
                    <span style={{ fontSize: '0.75rem', fontWeight: 600, color: '#94a3b8', width: '16px', textAlign: 'center', fontVariantNumeric: 'tabular-nums' }}>
                      {idx + 1}
                    </span>
                    {offer.thumbnail ? (
                      <img
                        src={offer.thumbnail}
                        alt=""
                        style={{ width: '40px', height: '40px', borderRadius: '8px', objectFit: 'contain', background: '#ffffff', border: '1px solid #e2e8f0', padding: '2px', flexShrink: 0 }}
                      />
                    ) : (
                      <div style={{ width: '40px', height: '40px', borderRadius: '8px', background: '#f1f5f9', flexShrink: 0 }} />
                    )}
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: '0.82rem', fontWeight: 600, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {offer.title}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', marginTop: '0.18rem', fontSize: '0.73rem', color: '#64748b', fontVariantNumeric: 'tabular-nums' }}>
                        <span style={{ padding: '0.05rem 0.4rem', borderRadius: '4px', background: st.bg, color: st.fg, fontWeight: 600 }}>
                          {offer.store_label}
                        </span>
                        <span style={{ fontWeight: 700, color: '#0f172a' }}>{formatBRL(offer.price)}</span>
                        {offer.discount_pct > 0 && (
                          <span style={{ color: '#059669', fontWeight: 600 }}>-{offer.discount_pct}%</span>
                        )}
                      </div>
                    </div>
                    <span style={{ fontSize: '0.73rem', fontWeight: 600, color: '#475569', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                      {offer.deliveries_count} grupos
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
        </div>
      )}

      {/* ================= ABA 3: VIP & GRUPOS (Posts por Grupo) ================= */}
      {activeSection === 'vip' && (
        <div className="dash-section-panel">
        {/* Posts por Grupo */}
        <div className="ripply-card">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.8rem', flexWrap: 'wrap', gap: '0.6rem' }}>
            <div>
              <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
                Posts por Grupo
              </h2>
              <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
                Distribuição hoje e em {currentMonth.label || 'mês vigente'} · clique em qualquer grupo para ver detalhes
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', flexWrap: 'wrap' }}>
              {[
                { key: 'all', label: `Todos (${postsByGroup.length})` },
                { key: 'whatsapp', label: 'WhatsApp' },
                { key: 'telegram', label: 'Telegram' },
                { key: 'attention', label: 'Com atenção' },
              ].map((flt) => (
                <button
                  key={flt.key}
                  type="button"
                  className={`dash-filter-pill ${groupChannelFilter === flt.key ? 'is-active' : ''}`}
                  onClick={() => setGroupChannelFilter(flt.key)}
                >
                  {flt.label}
                </button>
              ))}
              <button
                type="button"
                onClick={() => onNavigateTab && onNavigateTab('publications')}
                style={{ fontSize: '0.78rem', fontWeight: 600, color: '#64748b', marginLeft: '0.35rem' }}
              >
                Ver envios →
              </button>
            </div>
          </div>

          {!filteredPostsByGroup.length ? (
            <p style={{ color: '#64748b', fontSize: '0.82rem', margin: 0 }}>
              {postsByGroup.length ? 'Nenhum grupo corresponde a este filtro.' : 'Nenhum envio registrado por grupo ainda.'}
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="dash-table">
                <thead>
                  <tr style={{ textAlign: 'left' }}>
                    <th>Grupo</th>
                    <th style={{ textAlign: 'center' }}>Hoje</th>
                    <th style={{ width: '145px' }}>Total</th>
                    <th style={{ textAlign: 'center' }}>Falhas</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredPostsByGroup.map((row) => {
                    const barWidth = Math.round(((row.total_success || 0) / maxGroupPosts) * 100);
                    const isTg = row.channel === 'telegram' || String(row.group_name || '').startsWith('[Telegram]');
                    const displayName = isTg ? String(row.group_name || '').replace(/^\[Telegram\]\s*/i, '') : row.group_name;
                    return (
                      <tr
                        key={row.group_name}
                        className="dash-row-clickable"
                        onClick={() => setSelectedGroupRow({ ...row, isTg, displayName })}
                      >
                        <td style={{ fontWeight: 600, color: '#0f172a', maxWidth: '215px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {isTg && (
                            <span style={{
                              display: 'inline-block',
                              marginRight: '0.4rem',
                              padding: '0.06rem 0.36rem',
                              borderRadius: '4px',
                              fontSize: '0.64rem',
                              fontWeight: 800,
                              background: '#e0f2fe',
                              color: '#0284c7',
                              verticalAlign: 'middle',
                            }}>
                              TG
                            </span>
                          )}
                          {displayName}
                        </td>
                        <td style={{ textAlign: 'center', fontWeight: 600, color: row.today_success > 0 ? '#047857' : '#94a3b8' }}>
                          {row.today_success}
                        </td>
                        <td>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                            <span style={{ fontWeight: 600, color: '#0f172a', minWidth: '24px' }}>{row.total_success}</span>
                            <div className="ripply-progress-track">
                              <div className="ripply-progress-fill" style={{ width: `${barWidth}%`, background: '#0f172a' }} />
                            </div>
                          </div>
                        </td>
                        <td style={{ textAlign: 'center', fontWeight: 600, color: row.total_failed > 0 ? '#dc2626' : '#cbd5e1' }}>
                          {row.total_failed}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
        </div>
      )}

      {/* ================= ABA 4 (cont.): COMISSÕES & HISTÓRICO MENSAL ================= */}
      {activeSection === 'history' && (
        <div className="dash-section-panel" style={{ marginTop: '1rem' }}>
      {/* Controle de Comissões Mensais (R$) + Gráfico */}
      <div className="ripply-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem', flexWrap: 'wrap', gap: '0.6rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 800, color: '#0f172a' }}>
              Comissões & Evolução Mensal (R$)
            </h2>
            <span style={{ fontSize: '0.75rem', color: '#64748b' }}>
              Registre aqui os valores vistos na Shopee, Mercado Livre, Amazon, AliExpress e TikTok para acompanhar seu faturamento mês a mês
            </span>
          </div>
          <div style={{ textAlign: 'right' }}>
            <div style={{ fontSize: '0.69rem', fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>
              Total Acumulado
            </div>
            <div style={{ fontSize: '1.15rem', fontWeight: 800, color: '#047857', fontVariantNumeric: 'tabular-nums' }}>
              {formatBRL(totalRevenueAllMonths)}
            </div>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 300px), 1fr))', gap: '1.15rem', alignItems: 'start' }}>
          {/* Formulário rápido por mês */}
          <form onSubmit={handleSaveRevenue} style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.95rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', gap: '0.5rem', flexWrap: 'wrap' }}>
              <label style={{ fontSize: '0.76rem', fontWeight: 700, color: '#334155' }}>
                Mês de referência:
              </label>
              <select
                className="modern-input"
                value={revenueMonthKey}
                onChange={(e) => handleSelectRevenueMonth(e.target.value)}
                style={{ width: 'auto', minWidth: '150px', padding: '0.32rem 0.6rem', fontSize: '0.8rem' }}
              >
                {monthlyHistory.map((row) => (
                  <option key={`${row.year}-${row.month}`} value={`${row.year}-${row.month}`}>
                    {row.month_label}{row.is_current ? ' (Vigente)' : ''}
                  </option>
                ))}
              </select>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: '0.55rem', marginBottom: '0.75rem' }}>
              {[
                { key: 'revenue_shopee', label: 'Shopee (R$)' },
                { key: 'revenue_mercadolivre', label: 'Mercado Livre (R$)' },
                { key: 'revenue_amazon', label: 'Amazon (R$)' },
                { key: 'revenue_aliexpress', label: 'AliExpress (R$)' },
                { key: 'revenue_tiktok', label: 'TikTok (R$)' },
                { key: 'revenue_other', label: 'Outros / Low Ticket' },
              ].map((field) => (
                <label key={field.key} style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem', fontSize: '0.72rem', fontWeight: 600, color: '#475569' }}>
                  {field.label}
                  <input
                    type="text"
                    inputMode="decimal"
                    placeholder="0,00"
                    className="modern-input"
                    value={revenueForm[field.key]}
                    onChange={(e) => setRevenueForm((prev) => ({ ...prev, [field.key]: e.target.value }))}
                    style={{ padding: '0.38rem 0.55rem', fontSize: '0.82rem' }}
                  />
                </label>
              ))}
            </div>

            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
              <button
                type="submit"
                className="ripply-btn-dark"
                disabled={savingRevenue}
                style={{ fontSize: '0.78rem', padding: '0.45rem 0.9rem' }}
              >
                {savingRevenue ? 'Salvando...' : 'Salvar comissões do mês'}
              </button>
              {revenueFeedback && (
                <span style={{ fontSize: '0.75rem', fontWeight: 700, color: '#047857' }}>
                  {revenueFeedback}
                </span>
              )}
            </div>
          </form>

          {/* Gráfico visual de colunas mês a mês */}
          <div style={{ background: '#ffffff', border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.95rem' }}>
            <div style={{ fontSize: '0.76rem', fontWeight: 700, color: '#334155', marginBottom: '0.75rem' }}>
              Evolução do Faturamento (últimos meses)
            </div>
            {!revenueChartRows.length ? (
              <p style={{ fontSize: '0.8rem', color: '#64748b', margin: 0 }}>Sem dados mensais ainda.</p>
            ) : (
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: '0.65rem', height: '150px', paddingTop: '0.75rem' }}>
                {revenueChartRows.map((row) => {
                  const val = Number(row.revenue_total) || 0;
                  const heightPct = val > 0 ? Math.max(12, Math.round((val / maxRevenueBar) * 100)) : 4;
                  return (
                    <div
                      key={`bar-${row.year}-${row.month}`}
                      style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '0.3rem', height: '100%', justifyContent: 'flex-end' }}
                    >
                      <span style={{ fontSize: '0.7rem', fontWeight: 700, color: val > 0 ? '#047857' : '#94a3b8', fontVariantNumeric: 'tabular-nums' }}>
                        {val > 0 ? formatBRL(val) : 'R$ 0'}
                      </span>
                      <div
                        style={{
                          width: '100%',
                          maxWidth: '48px',
                          height: `${heightPct}%`,
                          borderRadius: '8px 8px 3px 3px',
                          background: row.is_current
                            ? 'linear-gradient(180deg, #10b981 0%, #047857 100%)'
                            : 'linear-gradient(180deg, #93c5fd 0%, #3b82f6 100%)',
                          transition: 'height 0.3s ease',
                        }}
                      />
                      <span style={{ fontSize: '0.69rem', fontWeight: row.is_current ? 700 : 500, color: '#475569', whiteSpace: 'nowrap' }}>
                        {row.month_label.slice(0, 3)}/{String(row.year).slice(-2)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Histórico Mensal de Links Enviados e Falhas */}
      <div className="ripply-card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.8rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Links Enviados e Falhas por Mês
            </h2>
            <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
              Histórico salvo mês a mês por loja (os contadores do painel zeram automaticamente todo dia 1)
            </span>
          </div>
          <span style={{ fontSize: '0.74rem', fontWeight: 600, color: '#475569' }}>
            {monthlyHistory.length} mês(es) registrado(s)
          </span>
        </div>

        {!monthlyHistory.length ? (
          <p style={{ color: '#64748b', fontSize: '0.82rem', margin: 0 }}>
            Nenhum histórico mensal registrado ainda.
          </p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="dash-table">
              <thead>
                <tr style={{ textAlign: 'left' }}>
                  <th>Mês</th>
                  <th style={{ textAlign: 'center' }}>Mercado Livre</th>
                  <th style={{ textAlign: 'center' }}>Amazon</th>
                  <th style={{ textAlign: 'center' }}>Shopee</th>
                  <th style={{ textAlign: 'center' }}>AliExpress</th>
                  {hasTiktokHistory && <th style={{ textAlign: 'center' }}>TikTok</th>}
                  <th style={{ textAlign: 'center' }}>Total Enviados</th>
                  <th style={{ textAlign: 'center' }}>Envios Falhados</th>
                  <th style={{ textAlign: 'center' }}>Links Falhados</th>
                  <th style={{ textAlign: 'right' }}>Comissão (R$)</th>
                </tr>
              </thead>
              <tbody>
                {monthlyHistory.map((row) => (
                  <tr key={`${row.year}-${row.month}`} style={row.is_current ? { background: '#f8fafc' } : undefined}>
                    <td style={{ fontWeight: 700, color: '#0f172a', whiteSpace: 'nowrap' }}>
                      {row.month_label}
                      {row.is_current && (
                        <span style={{
                          marginLeft: '0.45rem',
                          fontSize: '0.65rem',
                          fontWeight: 700,
                          padding: '0.1rem 0.42rem',
                          borderRadius: '999px',
                          background: '#eff6ff',
                          color: '#1d4ed8',
                        }}>
                          Vigente
                        </span>
                      )}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 600, color: '#854d0e', fontVariantNumeric: 'tabular-nums' }}>
                      {row.sent_mercadolivre}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 600, color: '#c2410c', fontVariantNumeric: 'tabular-nums' }}>
                      {row.sent_amazon}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 600, color: '#be123c', fontVariantNumeric: 'tabular-nums' }}>
                      {row.sent_shopee}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 600, color: '#b91c1c', fontVariantNumeric: 'tabular-nums' }}>
                      {row.sent_aliexpress || 0}
                    </td>
                    {hasTiktokHistory && (
                      <td style={{ textAlign: 'center', fontWeight: 600, color: '#334155', fontVariantNumeric: 'tabular-nums' }}>
                        {row.sent_tiktok}
                      </td>
                    )}
                    <td style={{ textAlign: 'center', fontWeight: 800, color: '#047857', fontVariantNumeric: 'tabular-nums' }}>
                      {row.sent_total}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 700, color: row.failed_deliveries > 0 ? '#dc2626' : '#94a3b8', fontVariantNumeric: 'tabular-nums' }}>
                      {row.failed_deliveries}
                    </td>
                    <td style={{ textAlign: 'center', fontWeight: 700, color: row.failed_offers > 0 ? '#b91c1c' : '#94a3b8', fontVariantNumeric: 'tabular-nums' }}>
                      {row.failed_offers}
                    </td>
                    <td style={{ textAlign: 'right', fontWeight: 800, color: (row.revenue_total || 0) > 0 ? '#047857' : '#94a3b8', fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
                      {formatBRL(row.revenue_total || 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
        </div>
      )}

      {/* ================= ABA 3 (cont.): MOVIMENTAÇÃO VIP ================= */}
      {activeSection === 'vip' && (
        <div className="dash-section-panel" style={{ marginTop: '1rem' }}>
      {/* Quadro de Respostas / Preferências do Grupo VIP (Enquetes) */}
      <div className="ripply-card" style={{ marginBottom: '1rem', background: 'linear-gradient(135deg, #f0fdf4 0%, #ffffff 65%, #eff6ff 100%)', border: '1px solid #bbf7d0' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.6rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Quadro de Respostas · O que o Grupo VIP Deseja
            </h2>
            <span style={{ fontSize: '0.74rem', color: '#475569' }}>
              O bot lê automaticamente os votos das enquetes no grupo e prioriza essas categorias e faixas de preço na fila
            </span>
          </div>
          {vipPollPrefs.preferred_price_label && (
            <span style={{
              fontSize: '0.72rem',
              fontWeight: 700,
              padding: '0.2rem 0.6rem',
              borderRadius: '999px',
              background: '#dcfce7',
              color: '#166534',
            }}>
              Faixa preferida: {vipPollPrefs.preferred_price_label}
            </span>
          )}
        </div>

        {(vipPollPrefs.top_topics || []).length > 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
            {vipPollPrefs.top_topics.map((topic, idx) => (
              <span
                key={topic.key}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: '0.4rem',
                  padding: '0.35rem 0.7rem',
                  borderRadius: '10px',
                  fontSize: '0.78rem',
                  fontWeight: 700,
                  background: idx === 0 ? '#047857' : '#ffffff',
                  color: idx === 0 ? '#ffffff' : '#0f172a',
                  border: idx === 0 ? '1px solid #047857' : '1px solid #cbd5e1',
                }}
              >
                <span>{topic.label}</span>
                <span style={{
                  fontSize: '0.7rem',
                  padding: '0.08rem 0.4rem',
                  borderRadius: '999px',
                  background: idx === 0 ? 'rgba(255,255,255,0.2)' : '#f1f5f9',
                  color: idx === 0 ? '#ffffff' : '#475569',
                }}>
                  {topic.votes} voto(s)
                </span>
              </span>
            ))}
          </div>
        ) : (
          <p style={{ margin: 0, fontSize: '0.8rem', color: '#475569' }}>
            {vipPollPrefs.summary || 'Aguardando os primeiros votos na enquete do Grupo VIP.'}
          </p>
        )}
      </div>

      {/* Movimentação do Grupo VIP (Entradas e Saídas + Motivo) */}
      <div className="ripply-card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.8rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Entradas e Saídas · {funnelSummary.vip_group_name || 'Garimpo de Ofertas'}
            </h2>
            <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
              Quem entrou pelo link de convite, quem saiu e o contexto detectado no WhatsApp
            </span>
          </div>
          <span style={{ fontSize: '0.75rem', fontWeight: 600, color: '#475569', fontVariantNumeric: 'tabular-nums' }}>
            Total atual: <strong style={{ color: '#047857' }}>{funnelSummary.vip_members_count ?? '—'}</strong> ·{' '}
            <span style={{ color: '#059669' }}>+{funnelSummary.vip_total_joins ?? 0}</span> /{' '}
            <span style={{ color: '#dc2626' }}>-{funnelSummary.vip_total_leaves ?? 0}</span>
          </span>
        </div>

        {!vipMemberEvents.length ? (
          <p style={{ color: '#64748b', fontSize: '0.82rem', margin: 0 }}>
            Nenhuma entrada ou saída registrada ainda. A leitura acontece automaticamente a cada ciclo.
          </p>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table className="dash-table">
              <thead>
                <tr style={{ textAlign: 'left' }}>
                  <th>Pessoa / Número</th>
                  <th style={{ width: '95px' }}>Evento</th>
                  <th>Motivo / Origem</th>
                </tr>
              </thead>
              <tbody>
                {vipMemberEvents.map((ev) => {
                  const isJoin = ev.event_type === 'joined';
                  return (
                    <tr key={ev.id}>
                      <td style={{ fontWeight: 600, color: '#0f172a', whiteSpace: 'nowrap' }}>
                        {ev.member_label}
                      </td>
                      <td>
                        <span style={{
                          display: 'inline-block',
                          padding: '0.14rem 0.5rem',
                          borderRadius: '999px',
                          fontSize: '0.71rem',
                          fontWeight: 700,
                          background: isJoin ? '#ecfdf5' : '#fef2f2',
                          color: isJoin ? '#047857' : '#dc2626',
                        }}>
                          {ev.event_label}
                        </span>
                      </td>
                      <td style={{ color: '#475569', fontSize: '0.79rem' }}>
                        {ev.reason || '—'}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
        </div>
      )}

      {/* ================= ABA 2: CANAIS & ESCALA ================= */}
      {activeSection === 'channels' && (
        <div className="dash-section-panel">
      {/* Central de Canais & Escala (Fases 2 e 3) */}
      <div className="ripply-card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 800, color: '#0f172a' }}>
              Central de Canais & Escala (Fases 2 e 3)
            </h2>
            <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: '0.15rem' }}>
              Controle em tempo real do YouTube Shorts, Pinterest API v5, Micro-verticais VIP, Meta Pixel (/vip) e Low Ticket (D+1)
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn-secondary"
              style={{ fontSize: '0.76rem', padding: '0.4rem 0.75rem' }}
              disabled={exportingAssets}
              onClick={handleExportAssets}
            >
              {exportingAssets ? 'Gerando...' : 'Gerar Pins & Vídeos'}
            </button>
            <button
              type="button"
              className="btn-primary"
              style={{ fontSize: '0.76rem', padding: '0.4rem 0.85rem' }}
              disabled={publishingShorts || !ytShorts.connected}
              onClick={handlePublishShorts}
              title={ytShorts.connected ? 'Subir próximos Shorts gerados hoje para o YouTube' : 'Conecte o YouTube primeiro'}
            >
              {publishingShorts ? 'Publicando...' : 'Publicar Shorts agora'}
            </button>
          </div>
        </div>

        {channelFeedback && (
          <div style={{ padding: '0.55rem 0.85rem', marginBottom: '0.85rem', background: '#ecfdf5', color: '#065f46', border: '1px solid #a7f3d0', borderRadius: '8px', fontSize: '0.79rem', fontWeight: 600 }}>
            {channelFeedback}
          </div>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 230px), 1fr))', gap: '0.85rem' }}>
          {/* Card 1: YouTube Shorts */}
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.9rem', background: '#ffffff' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.45rem' }}>
              <strong style={{ fontSize: '0.85rem', color: '#0f172a' }}>YouTube Shorts (API v3)</strong>
              <span style={{
                fontSize: '0.68rem', fontWeight: 700, padding: '0.15rem 0.5rem', borderRadius: '999px',
                background: ytShorts.connected ? '#ecfdf5' : '#fef2f2',
                color: ytShorts.connected ? '#047857' : '#b91c1c',
              }}>
                {ytShorts.connected ? 'Conectado' : 'Desconectado'}
              </span>
            </div>
            <div style={{ fontSize: '0.78rem', color: '#475569', lineHeight: 1.5 }}>
              <div>Vídeos gerados hoje: <strong>{ytShorts.videos_today ?? 0}</strong></div>
              <div>Enviados hoje: <strong>{ytShorts.uploaded_today ?? 0} / {ytShorts.daily_limit ?? 3}</strong></div>
            </div>
            {(ytShorts.recent_uploads || []).length > 0 && (
              <div style={{ marginTop: '0.55rem', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
                {ytShorts.recent_uploads.map((up) => (
                  <a
                    key={up.youtube_video_id}
                    href={up.youtube_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{ fontSize: '0.73rem', color: '#dc2626', fontWeight: 600, textDecoration: 'none' }}
                  >
                    ▶ [{up.store}] -{up.discount_pct}% · {up.youtube_video_id}
                  </a>
                ))}
              </div>
            )}
          </div>

          {/* Card 2: Pinterest API v5 */}
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.9rem', background: '#ffffff' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.45rem' }}>
              <strong style={{ fontSize: '0.85rem', color: '#0f172a' }}>Pinterest (API v5)</strong>
              <span style={{
                fontSize: '0.68rem', fontWeight: 700, padding: '0.15rem 0.5rem', borderRadius: '999px',
                background: pinterest.connected ? '#ecfdf5' : '#fffbeb',
                color: pinterest.connected ? '#047857' : '#b45309',
              }}>
                {pinterest.connected ? 'API Ativa' : 'Aguardando Trial'}
              </span>
            </div>
            <div style={{ fontSize: '0.78rem', color: '#475569', lineHeight: 1.5 }}>
              <div>Pins 1000×1500 gerados hoje: <strong>{pinterest.pins_today ?? 0}</strong></div>
              <div>Pasta (Board): <strong>{pinterest.board_id || 'A configurar após aprovação'}</strong></div>
            </div>
          </div>

          {/* Card 3: Micro-verticais VIP */}
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.9rem', background: '#ffffff' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.45rem' }}>
              <strong style={{ fontSize: '0.85rem', color: '#0f172a' }}>Micro-verticais VIP</strong>
              <span style={{
                fontSize: '0.68rem', fontWeight: 700, padding: '0.15rem 0.5rem', borderRadius: '999px',
                background: '#eff6ff', color: '#1d4ed8',
              }}>
                {vipVerticals.total_vip_groups ?? 0} VIP · {vipVerticals.segmented_groups ?? 0} nicho(s)
              </span>
            </div>
            <div style={{ fontSize: '0.76rem', color: '#475569', display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
              {(vipVerticals.groups || []).length > 0 ? (
                vipVerticals.groups.map((vg) => (
                  <div key={vg.name} style={{ display: 'flex', justifyContent: 'space-between', gap: '0.4rem' }}>
                    <span style={{ fontWeight: 600, color: '#0f172a', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {vg.is_vip ? '★ ' : ''}{vg.name}
                    </span>
                    <span style={{ color: '#64748b', flexShrink: 0 }}>
                      {vg.category_filter || 'todas'}
                    </span>
                  </div>
                ))
              ) : (
                <span>Nenhum grupo VIP configurado</span>
              )}
            </div>
            <button
              type="button"
              className="btn-text-action"
              style={{ marginTop: '0.5rem', padding: 0, fontSize: '0.75rem' }}
              onClick={() => onNavigateTab && onNavigateTab('automation')}
            >
              Gerenciar grupos e categorias →
            </button>
          </div>

          {/* Card 4: Fase 3 (Meta Pixel & Low Ticket) */}
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.9rem', background: '#ffffff' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.45rem' }}>
              <strong style={{ fontSize: '0.85rem', color: '#0f172a' }}>Fase 3 · Pixel & Low Ticket</strong>
              <span style={{
                fontSize: '0.68rem', fontWeight: 700, padding: '0.15rem 0.5rem', borderRadius: '999px',
                background: phase3.meta_pixel_active ? '#ecfdf5' : '#f1f5f9',
                color: phase3.meta_pixel_active ? '#047857' : '#475569',
              }}>
                {phase3.meta_pixel_active ? 'Pixel Ativo' : 'Pixel Pendente'}
              </span>
            </div>
            <div style={{ fontSize: '0.77rem', color: '#475569', lineHeight: 1.55 }}>
              <div>Meta Pixel: <strong>{phase3.meta_pixel_id || 'Aguardando ID'}</strong></div>
              <div>
                Low Ticket (D+1):{' '}
                <strong>{phase3.low_ticket_enabled && phase3.low_ticket_title ? `${phase3.low_ticket_title} (${phase3.low_ticket_price || 'ativo'})` : 'Desativado'}</strong>
              </div>
            </div>
            {phase3.vip_preview_url && (
              <a
                href={phase3.vip_preview_url}
                target="_blank"
                rel="noopener noreferrer"
                style={{ display: 'inline-block', marginTop: '0.5rem', fontSize: '0.75rem', color: '#0284c7', fontWeight: 600, textDecoration: 'none' }}
              >
                Abrir landing /vip (preview) →
              </a>
            )}
          </div>
        </div>
      </div>

      {/* Meta Ads · Acompanhamento da Campanha Grupo VIP */}
      <div className="ripply-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem', flexWrap: 'wrap', gap: '0.6rem' }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.55rem', flexWrap: 'wrap' }}>
              <h2 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 800, color: '#0f172a' }}>
                Meta Ads · Campanha Grupo VIP
              </h2>
              <span style={{
                fontSize: '0.69rem', fontWeight: 700, padding: '0.16rem 0.55rem', borderRadius: '999px',
                background: metaAds.status === 'Ativo' ? '#ecfdf5' : metaAds.status === 'Pausado' ? '#fef2f2' : '#eff6ff',
                color: metaAds.status === 'Ativo' ? '#047857' : metaAds.status === 'Pausado' ? '#b91c1c' : '#1d4ed8',
              }}>
                {metaAds.status || 'Em análise'}
              </span>
              {metaAds.winner_ad && (
                <span style={{
                  fontSize: '0.69rem', fontWeight: 700, padding: '0.16rem 0.55rem', borderRadius: '999px',
                  background: '#fefce8', color: '#854d0e',
                }}>
                  Vencedor: {metaAds.winner_ad}
                </span>
              )}
            </div>
            <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: '0.18rem' }}>
              {metaAds.campaign_name || 'Garimpo de Ofertas - Grupo VIP (Tráfego)'} · Conta {metaAds.ad_account_id || '329830964423869'} · Orçamento {formatBRL(metaAds.daily_budget ?? 10)}/dia
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <button
              type="button"
              className="ripply-btn-outline"
              style={{ fontSize: '0.76rem', padding: '0.4rem 0.78rem' }}
              onClick={() => { setEditingMetaAds((v) => !v); setMetaAdsFeedback(''); }}
            >
              {editingMetaAds ? 'Fechar edição' : 'Atualizar resultados'}
            </button>
            <a
              href={metaAds.ads_manager_url || 'https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=329830964423869'}
              target="_blank"
              rel="noopener noreferrer"
              className="ripply-btn-dark"
              style={{ fontSize: '0.76rem', padding: '0.4rem 0.78rem', textDecoration: 'none' }}
            >
              Abrir Meta Ads ↗
            </a>
          </div>
        </div>

        {/* KPIs principais da campanha */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(135px, 1fr))', gap: '0.65rem', marginBottom: '0.85rem' }}>
          {[
            { label: 'Saldo Restante', value: formatBRL(metaAds.remaining_balance ?? 49.99), sub: `de ${formatBRL(metaAds.budget_total ?? 49.99)}`, color: '#047857' },
            { label: 'Valor Gasto', value: formatBRL(metaAds.amount_spent ?? 0), sub: `${formatBRL(metaAds.daily_budget ?? 10)}/dia`, color: '#0f172a' },
            { label: 'Cliques no Link', value: String(metaAds.link_clicks ?? 0), sub: `CTR ${metaAds.ctr ?? 0}%`, color: '#1d4ed8' },
            { label: 'CPC Médio', value: formatBRL(metaAds.cpc ?? 0), sub: `${metaAds.impressions ?? 0} impr.`, color: '#7c3aed' },
            { label: 'Views /vip', value: String(metaAds.landing_page_views ?? 0), sub: `CPV ${formatBRL(metaAds.cost_per_lpv ?? 0)}`, color: '#0369a1' },
            { label: 'Entradas VIP (30d)', value: String(metaAds.vip_joins_30d ?? 0), sub: metaAds.cost_per_vip_join > 0 ? `${formatBRL(metaAds.cost_per_vip_join)}/membro` : 'via WhatsApp', color: '#059669' },
          ].map((kpi) => (
            <div key={kpi.label} style={{ background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '10px', padding: '0.65rem 0.75rem' }}>
              <div style={{ fontSize: '0.68rem', fontWeight: 700, color: '#64748b', textTransform: 'uppercase' }}>{kpi.label}</div>
              <div style={{ fontSize: '1.05rem', fontWeight: 800, color: kpi.color, marginTop: '0.15rem', fontVariantNumeric: 'tabular-nums' }}>{kpi.value}</div>
              <div style={{ fontSize: '0.7rem', color: '#64748b', marginTop: '0.1rem' }}>{kpi.sub}</div>
            </div>
          ))}
        </div>

        {/* Comparativo AD01 (Banner) vs AD02 (Vídeo 9:16) */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '0.65rem', marginBottom: editingMetaAds ? '0.9rem' : '0' }}>
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '10px', padding: '0.7rem 0.85rem', background: '#ffffff' }}>
            <div style={{ fontSize: '0.76rem', fontWeight: 700, color: '#0f172a' }}>AD01 · Banner Grupo VIP (Feed 1:1)</div>
            <div style={{ fontSize: '0.74rem', color: '#475569', marginTop: '0.25rem', fontVariantNumeric: 'tabular-nums' }}>
              Cliques: <strong>{metaAds.ad1_clicks ?? 0}</strong> · Gasto: <strong>{formatBRL(metaAds.ad1_spent ?? 0)}</strong> · CPC: <strong>{formatBRL(metaAds.ad1_cpc ?? 0)}</strong>
            </div>
          </div>
          <div style={{ border: '1px solid #e2e8f0', borderRadius: '10px', padding: '0.7rem 0.85rem', background: '#ffffff' }}>
            <div style={{ fontSize: '0.76rem', fontWeight: 700, color: '#0f172a' }}>AD02 · Vídeo Ofertas Reais (Reels/Stories 9:16)</div>
            <div style={{ fontSize: '0.74rem', color: '#475569', marginTop: '0.25rem', fontVariantNumeric: 'tabular-nums' }}>
              Cliques: <strong>{metaAds.ad2_clicks ?? 0}</strong> · Gasto: <strong>{formatBRL(metaAds.ad2_spent ?? 0)}</strong> · CPC: <strong>{formatBRL(metaAds.ad2_cpc ?? 0)}</strong>
            </div>
          </div>
        </div>

        {metaAdsFeedback && (
          <div style={{ marginTop: '0.55rem', fontSize: '0.75rem', fontWeight: 700, color: '#047857' }}>
            {metaAdsFeedback}
          </div>
        )}

        {editingMetaAds && (
          <form onSubmit={handleSaveMetaAds} style={{ marginTop: '0.75rem', background: '#f8fafc', border: '1px solid #e2e8f0', borderRadius: '12px', padding: '0.9rem' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(135px, 1fr))', gap: '0.55rem', marginBottom: '0.75rem' }}>
              <label style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem', fontSize: '0.71rem', fontWeight: 600, color: '#475569' }}>
                Status
                <select
                  className="modern-input"
                  value={metaAdsForm.status}
                  onChange={(e) => setMetaAdsForm((p) => ({ ...p, status: e.target.value }))}
                  style={{ padding: '0.36rem 0.5rem', fontSize: '0.8rem' }}
                >
                  <option value="Em processamento">Em processamento</option>
                  <option value="Em análise">Em análise</option>
                  <option value="Ativo">Ativo</option>
                  <option value="Pausado">Pausado</option>
                  <option value="Concluído">Concluído</option>
                </select>
              </label>
              {[
                { key: 'amount_spent', label: 'Valor Gasto (R$)' },
                { key: 'budget_total', label: 'Saldo Carregado (R$)' },
                { key: 'impressions', label: 'Impressões' },
                { key: 'reach', label: 'Alcance' },
                { key: 'link_clicks', label: 'Cliques no Link' },
                { key: 'landing_page_views', label: 'Views da Página /vip' },
                { key: 'ad1_clicks', label: 'AD01 Cliques' },
                { key: 'ad1_spent', label: 'AD01 Gasto (R$)' },
                { key: 'ad2_clicks', label: 'AD02 Cliques' },
                { key: 'ad2_spent', label: 'AD02 Gasto (R$)' },
              ].map((f) => (
                <label key={f.key} style={{ display: 'flex', flexDirection: 'column', gap: '0.2rem', fontSize: '0.71rem', fontWeight: 600, color: '#475569' }}>
                  {f.label}
                  <input
                    type="text"
                    inputMode="decimal"
                    className="modern-input"
                    value={metaAdsForm[f.key]}
                    onChange={(e) => setMetaAdsForm((p) => ({ ...p, [f.key]: e.target.value }))}
                    style={{ padding: '0.36rem 0.5rem', fontSize: '0.8rem' }}
                  />
                </label>
              ))}
            </div>
            <button
              type="submit"
              className="ripply-btn-dark"
              disabled={savingMetaAds}
              style={{ fontSize: '0.78rem', padding: '0.45rem 0.9rem' }}
            >
              {savingMetaAds ? 'Salvando...' : 'Salvar resultados do Meta Ads'}
            </button>
          </form>
        )}
      </div>

      {/* Stories para Status / Grupo do WhatsApp (1080x1920) */}
      <div className="ripply-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem', flexWrap: 'wrap', gap: '0.6rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.96rem', fontWeight: 800, color: '#0f172a' }}>
              Stories para Status do WhatsApp (1080×1920)
            </h2>
            <div style={{ fontSize: '0.75rem', color: '#64748b', marginTop: '0.15rem' }}>
              Arte pronta no estilo "Olha esse achadinho:" — baixe pelo celular, copie o link e poste no Status do Grupo VIP
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', alignItems: 'center' }}>
            {(waStories.items || []).length > 0 && (
              <>
                <input
                  type="text"
                  value={storyTargetGroup}
                  onChange={(e) => setStoryTargetGroup(e.target.value)}
                  placeholder="Nome do grupo WhatsApp"
                  aria-label="Grupo de destino dos Stories"
                  style={{
                    fontSize: '0.75rem',
                    padding: '0.38rem 0.6rem',
                    borderRadius: '8px',
                    border: '1px solid #cbd5e1',
                    width: '150px',
                  }}
                />
                <button
                  type="button"
                  className="ripply-btn-dark"
                  style={{ fontSize: '0.76rem', padding: '0.42rem 0.85rem', background: '#15803d' }}
                  disabled={sendingStories}
                  onClick={() => handleSendStoriesToGroup()}
                >
                  {sendingStories ? 'Enviando p/ WhatsApp...' : 'Enviar todos p/ WhatsApp'}
                </button>
                <button
                  type="button"
                  className="ripply-btn-outline"
                  style={{ fontSize: '0.76rem', padding: '0.42rem 0.85rem' }}
                  onClick={handleDownloadAllStoryLinks}
                >
                  Baixar todos os links (.txt)
                </button>
              </>
            )}
            <button
              type="button"
              className="ripply-btn-dark"
              style={{ fontSize: '0.76rem', padding: '0.42rem 0.85rem' }}
              disabled={exportingStories}
              onClick={handleExportStories}
            >
              {exportingStories ? 'Gerando Stories...' : 'Gerar Stories agora'}
            </button>
          </div>
        </div>

        {!(waStories.items || []).length ? (
          <p style={{ margin: 0, fontSize: '0.82rem', color: '#64748b' }}>
            Nenhum Story gerado hoje ainda. Clique em <strong>Gerar Stories agora</strong> para criar as artes das melhores ofertas.
          </p>
        ) : (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(185px, 1fr))', gap: '0.9rem' }}>
            {(waStories.items || []).map((st) => {
              const storyKey = st.offer_id || st.filename;
              const isCopied = copiedStoryId === storyKey;
              return (
                <div
                  key={storyKey}
                  style={{
                    border: '1px solid #e2e8f0',
                    borderRadius: '12px',
                    overflow: 'hidden',
                    background: '#ffffff',
                    display: 'flex',
                    flexDirection: 'column',
                  }}
                >
                  <a href={st.image_url} target="_blank" rel="noopener noreferrer" style={{ display: 'block', background: '#0f172a' }}>
                    <img
                      src={st.image_url}
                      alt={st.title}
                      loading="lazy"
                      style={{ width: '100%', aspectRatio: '9 / 16', objectFit: 'cover', display: 'block' }}
                    />
                  </a>
                  <div style={{ padding: '0.6rem', display: 'flex', flexDirection: 'column', gap: '0.35rem', flex: 1 }}>
                    <div style={{ fontSize: '0.73rem', fontWeight: 700, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {st.title}
                    </div>
                    <div style={{ fontSize: '0.72rem', color: '#047857', fontWeight: 700, display: 'flex', justifyContent: 'space-between' }}>
                      <span>{formatBRL(st.price)}</span>
                      {st.discount_pct > 0 && <span>-{st.discount_pct}%</span>}
                    </div>
                    {st.link ? (
                      <a
                        href={st.link}
                        target="_blank"
                        rel="noopener noreferrer"
                        title={st.link}
                        style={{
                          fontSize: '0.66rem',
                          color: '#2563eb',
                          background: '#f1f5f9',
                          borderRadius: '6px',
                          padding: '0.24rem 0.4rem',
                          whiteSpace: 'nowrap',
                          overflow: 'hidden',
                          textOverflow: 'ellipsis',
                          textDecoration: 'none',
                          display: 'block',
                        }}
                      >
                        {st.link}
                      </a>
                    ) : (
                      <div style={{ fontSize: '0.66rem', color: '#dc2626' }}>Sem link salvo</div>
                    )}
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem', marginTop: 'auto', paddingTop: '0.25rem' }}>
                      <button
                        type="button"
                        className="ripply-btn-dark"
                        style={{ width: '100%', justifyContent: 'center', fontSize: '0.7rem', padding: '0.38rem 0.45rem' }}
                        onClick={() => handleDownloadStoryWithLink(st)}
                      >
                        Baixar + Copiar Link
                      </button>
                      <div style={{ display: 'flex', gap: '0.3rem' }}>
                        <button
                          type="button"
                          className="ripply-btn-outline"
                          style={{ flex: 1, justifyContent: 'center', fontSize: '0.68rem', padding: '0.32rem 0.35rem' }}
                          onClick={() => handleCopyStoryLink(st)}
                        >
                          {isCopied ? 'Copiado!' : 'Copiar Link'}
                        </button>
                        <button
                          type="button"
                          className="ripply-btn-outline"
                          style={{ flex: 1, justifyContent: 'center', fontSize: '0.68rem', padding: '0.32rem 0.35rem' }}
                          onClick={() => handleDownloadStoryLinkTxt(st)}
                        >
                          Link (.txt)
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
        </div>
      )}

      {/* ================= ABA 3 (cont.): GRUPOS AUTORIZADOS ================= */}
      {activeSection === 'vip' && (
        <div className="dash-section-panel" style={{ marginTop: '1rem' }}>
      {/* Grupos Autorizados (Expansível) */}
      <div className="ripply-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
            Grupos Autorizados do WhatsApp
          </h2>
          <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
            Clique para expandir origens e destinos
          </span>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 260px), 1fr))', gap: '0.85rem' }}>
          <GroupDropdown
            label="Grupos de Origem (Monitorados)"
            groups={groups.sources || []}
            emptyText="Nenhum grupo de origem cadastrado"
            accent="blue"
          />
          <GroupDropdown
            label="Grupos de Destino (Recebem Ofertas)"
            groups={groups.destinations || []}
            emptyText="Nenhum grupo de destino autorizado"
            accent="green"
          />
        </div>
      </div>
        </div>
      )}

      {/* Barra de Comando Rápido (Ctrl+K) */}
      {cmdOpen && (
        <div className="cmdk-overlay" onClick={() => setCmdOpen(false)}>
          <div className="cmdk-modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Busca rápida">
            <div className="cmdk-input-wrap">
              <Icon name="search" size={16} color="#64748b" />
              <input
                type="text"
                autoFocus
                className="cmdk-input"
                placeholder="Buscar grupo, seção ou ação rápida..."
                value={cmdQuery}
                onChange={(e) => setCmdQuery(e.target.value)}
              />
              <button type="button" className="cmdk-esc" onClick={() => setCmdOpen(false)}>ESC</button>
            </div>
            <div className="cmdk-list">
              {[
                { type: 'Ação', label: 'Sincronizar cliques oficiais agora', run: () => { setCmdOpen(false); handleSyncClicks(); } },
                { type: 'Ação', label: 'Abrir aba Pedidos e cliques', run: () => { setCmdOpen(false); onNavigateTab && onNavigateTab('orders'); } },
                { type: 'Ação', label: 'Ir para Enviar ofertas (novo disparo)', run: () => { setCmdOpen(false); onNavigateTab && onNavigateTab('automation'); } },
                { type: 'Seção', label: 'Dashboard · Resumo', run: () => { setCmdOpen(false); handleSelectSection('overview'); } },
                { type: 'Seção', label: 'Dashboard · Vendas & Origem (Meta Ads)', run: () => { setCmdOpen(false); handleSelectSection('sales'); } },
                { type: 'Seção', label: 'Dashboard · Canais & Escala (YT/TikTok/Stories)', run: () => { setCmdOpen(false); handleSelectSection('channels'); } },
                { type: 'Seção', label: 'Dashboard · VIP & Grupos (Enquetes e Posts)', run: () => { setCmdOpen(false); handleSelectSection('vip'); } },
                { type: 'Seção', label: 'Dashboard · Ofertas & Histórico Mensal', run: () => { setCmdOpen(false); handleSelectSection('history'); } },
                ...postsByGroup.map((row) => {
                  const isTg = row.channel === 'telegram' || String(row.group_name || '').startsWith('[Telegram]');
                  const displayName = isTg ? String(row.group_name || '').replace(/^\[Telegram\]\s*/i, '') : row.group_name;
                  return {
                    type: isTg ? 'Telegram' : 'WhatsApp',
                    label: `${displayName} (${row.today_success} hoje · ${row.total_success} mês)`,
                    run: () => {
                      setCmdOpen(false);
                      handleSelectSection('vip');
                      setSelectedGroupRow({ ...row, isTg, displayName });
                    },
                  };
                }),
              ]
                .filter((item) => !cmdQuery.trim() || item.label.toLowerCase().includes(cmdQuery.trim().toLowerCase()) || item.type.toLowerCase().includes(cmdQuery.trim().toLowerCase()))
                .slice(0, 10)
                .map((item, i) => (
                  <button key={`${item.type}-${i}`} type="button" className="cmdk-item" onClick={item.run}>
                    <span className="cmdk-item-type">{item.type}</span>
                    <span className="cmdk-item-label">{item.label}</span>
                  </button>
                ))}
            </div>
          </div>
        </div>
      )}

      {/* Gaveta Lateral Deslizante — Detalhe do Grupo */}
      {selectedGroupRow && (
        <div className="group-drawer-backdrop" onClick={() => setSelectedGroupRow(null)}>
          <aside className="group-drawer-panel" onClick={(e) => e.stopPropagation()} aria-label="Detalhes do grupo">
            <div className="group-drawer-head">
              <div>
                <span className={`group-drawer-pill ${selectedGroupRow.isTg ? 'is-tg' : 'is-wa'}`}>
                  {selectedGroupRow.isTg ? 'Telegram' : 'WhatsApp'}
                </span>
                <h3 className="group-drawer-title">{selectedGroupRow.displayName}</h3>
              </div>
              <button type="button" className="group-drawer-close" onClick={() => setSelectedGroupRow(null)}>✕</button>
            </div>

            <div className="group-drawer-kpis">
              <div className="group-drawer-kpi">
                <span>Hoje</span>
                <strong style={{ color: selectedGroupRow.today_success > 0 ? '#047857' : '#64748b' }}>
                  {selectedGroupRow.today_success || 0}
                </strong>
              </div>
              <div className="group-drawer-kpi">
                <span>Total no mês</span>
                <strong>{selectedGroupRow.total_success || 0}</strong>
              </div>
              <div className="group-drawer-kpi">
                <span>Falhas</span>
                <strong style={{ color: (selectedGroupRow.total_failed || 0) > 0 ? '#dc2626' : '#64748b' }}>
                  {selectedGroupRow.total_failed || 0}
                </strong>
              </div>
            </div>

            <div className="group-drawer-info">
              <div className="group-drawer-info-row">
                <span>Último envio confirmado</span>
                <strong>
                  {selectedGroupRow.last_sent_at
                    ? new Date(selectedGroupRow.last_sent_at).toLocaleString('pt-BR')
                    : 'Nenhum envio neste mês'}
                </strong>
              </div>
              <div className="group-drawer-info-row">
                <span>Diagnóstico rápido</span>
                <strong>
                  {selectedGroupRow.today_success > 0
                    ? 'Ativo e recebendo ofertas normalmente hoje.'
                    : (selectedGroupRow.total_success > 0
                        ? 'Sem disparos hoje ainda (aguardando próxima janela/rotação).'
                        : 'Sem envios no mês — confira se o nome exato está visível no app.')}
                </strong>
              </div>
            </div>

            <div style={{ marginTop: 'auto', display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
              <button
                type="button"
                className="ripply-btn-dark"
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={() => {
                  setSelectedGroupRow(null);
                  onNavigateTab && onNavigateTab('publications');
                }}
              >
                Abrir histórico completo de envios →
              </button>
              <button
                type="button"
                className="ripply-btn-outline"
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={() => setSelectedGroupRow(null)}
              >
                Fechar detalhes
              </button>
            </div>
          </aside>
        </div>
      )}
    </div>
  );
}
