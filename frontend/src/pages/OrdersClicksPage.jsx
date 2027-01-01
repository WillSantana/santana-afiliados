import React, { useState, useEffect, useCallback, useMemo } from 'react';
import { api } from '../services/api';
import { Icon } from '../components/Icons';

function formatBRL(value) {
  if (value == null || Number.isNaN(Number(value))) return '—';
  return Number(value).toLocaleString('pt-BR', {
    style: 'currency',
    currency: 'BRL',
  });
}

const STORE_STYLES = {
  mercadolivre: { bg: '#fefce8', fg: '#854d0e', short: 'ML' },
  amazon: { bg: '#fff7ed', fg: '#c2410c', short: 'AMZ' },
  shopee: { bg: '#fff1f2', fg: '#be123c', short: 'SHP' },
  tiktok: { bg: '#f1f5f9', fg: '#0f172a', short: 'TTK' },
};

export default function OrdersClicksPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [storeFilter, setStoreFilter] = useState('all');

  const loadReport = useCallback(async (forceRefresh = false) => {
    try {
      setError('');
      if (forceRefresh) setRefreshing(true);
      else setLoading(true);
      const res = await api.getSalesReport(forceRefresh);
      setData(res);
    } catch (err) {
      setError(err.message || 'Falha ao carregar relatório de pedidos e cliques');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadReport(false);
  }, [loadReport]);

  const handleFullSync = async () => {
    setRefreshing(true);
    setError('');
    try {
      await api.syncAffiliateClicks().catch(() => {});
      await loadReport(true);
    } catch (err) {
      setError(err.message || 'Erro ao sincronizar');
      setRefreshing(false);
    }
  };

  const orders = data?.items || [];
  const byOrigin = data?.by_origin || [];
  const storeTotals = data?.store_totals || [];
  const mostClickable = data?.most_clickable_offers || [];

  const filteredClickable = useMemo(() => {
    if (storeFilter === 'all') return mostClickable;
    return mostClickable.filter((it) => it.store === storeFilter);
  }, [mostClickable, storeFilter]);

  return (
    <div style={{ paddingBottom: '2.5rem' }}>
      {/* Cabeçalho */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-end', marginBottom: '1.35rem', flexWrap: 'wrap', gap: '0.85rem' }}>
        <div>
          <h1 style={{ fontSize: '1.45rem', fontWeight: 700, color: '#0f172a', margin: 0, letterSpacing: '-0.025em' }}>
            Pedidos e Mais Clicáveis
          </h1>
          <p style={{ fontSize: '0.82rem', color: '#64748b', margin: '0.25rem 0 0 0' }}>
            Vendas confirmadas/pendentes por produto e origem + ranking dos achados com maior poder de clique
          </p>
        </div>

        <button
          type="button"
          className="ripply-btn-dark"
          onClick={handleFullSync}
          disabled={refreshing}
        >
          <Icon name="refresh" size={14} color="#ffffff" />
          {refreshing ? 'Atualizando...' : 'Atualizar Pedidos e Cliques'}
        </button>
      </div>

      {error && (
        <div style={{ padding: '0.75rem 1rem', marginBottom: '1rem', background: '#fef2f2', color: '#b91c1c', borderRadius: '10px', border: '1px solid #fecaca', fontSize: '0.82rem' }}>
          {error}
        </div>
      )}

      {/* KPIs Principais com Comissões Separadas + Total */}
      <div className="dash-kpi-grid" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(185px, 1fr))' }}>
        <div className="dash-kpi-card dash-kpi-accent" style={{ '--kpi-accent': '#e11d48' }}>
          <div className="dash-kpi-label">Comissão Shopee ({data?.days || 60}d)</div>
          <div className="dash-kpi-value" style={{ color: '#be123c' }}>
            {formatBRL(data?.shopee_commission ?? data?.commissions_summary?.shopee ?? 0)}
          </div>
          <div className="dash-kpi-sub">
            <strong>{data?.shopee_orders ?? 0}</strong> pedido(s) · Shopee Open API
          </div>
        </div>

        <div className="dash-kpi-card dash-kpi-accent" style={{ '--kpi-accent': '#eab308' }}>
          <div className="dash-kpi-label">Comissão Mercado Livre</div>
          <div className="dash-kpi-value" style={{ color: '#a16207' }}>
            {formatBRL(data?.mercadolivre_commission ?? data?.commissions_summary?.mercadolivre ?? 0)}
          </div>
          <div className="dash-kpi-sub">
            <strong>{data?.mercadolivre_orders ?? 0}</strong> pedido(s) · Painel Afiliados ML
          </div>
        </div>

        <div className="dash-kpi-card dash-kpi-accent" style={{ '--kpi-accent': '#10b981' }}>
          <div className="dash-kpi-label">Total de Comissões</div>
          <div className="dash-kpi-value" style={{ color: '#047857' }}>
            {formatBRL(
              Number(data?.shopee_commission ?? data?.commissions_summary?.shopee ?? 0)
              + Number(data?.mercadolivre_commission ?? data?.commissions_summary?.mercadolivre ?? 0)
              + Number(data?.commissions_summary?.amazon ?? 0)
              + Number(data?.commissions_summary?.tiktok ?? 0)
              + Number(data?.commissions_summary?.other ?? 0)
            )}
          </div>
          <div className="dash-kpi-sub">
            <strong style={{ color: '#059669' }}>{data?.completed_orders ?? 0}</strong> concl. ·{' '}
            <strong style={{ color: '#d97706' }}>{data?.pending_orders ?? 0}</strong> pend.
          </div>
        </div>

        <div className="dash-kpi-card dash-kpi-accent" style={{ '--kpi-accent': '#2563eb' }}>
          <div className="dash-kpi-label">Pedidos & Cliques ({data?.days || 60}d)</div>
          <div className="dash-kpi-value">{data?.total_orders_all ?? 0}</div>
          <div className="dash-kpi-sub">
            <strong>{data?.total_clicks_all ?? 0}</strong> cliques oficiais · {mostClickable.length} no ranking
          </div>
        </div>
      </div>

      {/* Resumo por Loja (ML, Shopee, Amazon, TikTok) */}
      <div className="ripply-card" style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.8rem', flexWrap: 'wrap', gap: '0.5rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
              Cliques e Pedidos por Loja
            </h2>
            <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
              Shopee detalha cada pedido via Open API; Mercado Livre e Amazon consolidam o total oficial do painel
            </span>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))', gap: '0.75rem' }}>
          {storeTotals.map((stRow) => {
            const st = STORE_STYLES[stRow.store] || STORE_STYLES.mercadolivre;
            return (
              <div
                key={stRow.store}
                style={{
                  border: '1px solid #e2e8f0',
                  borderRadius: '12px',
                  padding: '0.85rem',
                  background: '#ffffff',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '0.45rem',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <span style={{ fontWeight: 700, fontSize: '0.88rem', color: '#0f172a' }}>{stRow.label}</span>
                  <span style={{ fontSize: '0.68rem', fontWeight: 800, padding: '0.16rem 0.45rem', borderRadius: '6px', background: st.bg, color: st.fg }}>
                    {st.short}
                  </span>
                </div>
                <div style={{ display: 'flex', gap: '1.1rem', fontVariantNumeric: 'tabular-nums', marginTop: '0.15rem' }}>
                  <div>
                    <div style={{ fontSize: '0.7rem', color: '#64748b' }}>Pedidos</div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: stRow.orders_month > 0 ? '#047857' : '#64748b' }}>
                      {stRow.orders_month}
                    </div>
                  </div>
                  <div>
                    <div style={{ fontSize: '0.7rem', color: '#64748b' }}>Cliques no mês</div>
                    <div style={{ fontSize: '1.15rem', fontWeight: 800, color: '#0f172a' }}>
                      {stRow.clicks_month}
                    </div>
                  </div>
                </div>
                {stRow.panel_url && (
                  <a
                    href={stRow.panel_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    style={{ fontSize: '0.73rem', fontWeight: 600, color: '#0284c7', marginTop: '0.2rem' }}
                  >
                    Abrir relatório oficial →
                  </a>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Pedidos que Saíram + Origem das Vendas */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 380px), 1fr))', gap: '1rem', marginBottom: '1rem' }}>
        <div className="ripply-card" style={{ gridColumn: 'span 2' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.85rem', flexWrap: 'wrap', gap: '0.5rem' }}>
            <div>
              <h2 style={{ margin: 0, fontSize: '0.95rem', fontWeight: 700, color: '#0f172a' }}>
                Pedidos que Saíram (Todas as Lojas · Shopee + Mercado Livre)
              </h2>
              <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
                Lista real dos produtos comprados pelos seus links em todas as lojas nos últimos {data?.days || 60} dias
              </span>
            </div>
            <span style={{ fontSize: '0.75rem', fontWeight: 700, color: '#047857' }}>
              {orders.length} pedido(s)
            </span>
          </div>

          {loading ? (
            <p style={{ color: '#64748b', fontSize: '0.84rem', margin: 0 }}>Carregando pedidos...</p>
          ) : !orders.length ? (
            <p style={{ color: '#64748b', fontSize: '0.84rem', margin: 0 }}>
              Nenhum pedido detalhado retornado no período. Clique em "Atualizar Pedidos e Cliques" para consultar novamente.
            </p>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table className="dash-table">
                <thead>
                  <tr style={{ textAlign: 'left' }}>
                    <th>Data</th>
                    <th>Produto</th>
                    <th style={{ textAlign: 'right' }}>Valor</th>
                    <th style={{ textAlign: 'right' }}>Comissão</th>
                    <th style={{ textAlign: 'center' }}>Status</th>
                    <th>Origem (Canal / Grupo)</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((ord) => {
                    const isDone = ord.status_raw === 'COMPLETED';
                    return (
                      <tr key={ord.conversion_id || `${ord.date}-${ord.product_name}`}>
                        <td style={{ whiteSpace: 'nowrap', fontSize: '0.77rem', color: '#475569', fontVariantNumeric: 'tabular-nums' }}>
                          {ord.date}
                        </td>
                        <td style={{ fontWeight: 600, color: '#0f172a', maxWidth: '300px' }}>
                          <div>{ord.product_name}</div>
                          <div style={{ marginTop: '0.18rem' }}>
                            <span style={{
                              display: 'inline-block',
                              fontSize: '0.66rem',
                              fontWeight: 800,
                              padding: '0.08rem 0.42rem',
                              borderRadius: '5px',
                              background: ord.store === 'Mercado Livre' ? '#fefce8' : (ord.store === 'Amazon' ? '#fff7ed' : '#fff1f2'),
                              color: ord.store === 'Mercado Livre' ? '#854d0e' : (ord.store === 'Amazon' ? '#c2410c' : '#be123c'),
                            }}>
                              {ord.store || 'Shopee'}
                            </span>
                          </div>
                        </td>
                        <td style={{ textAlign: 'right', fontWeight: 600, color: '#334155', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                          {formatBRL(ord.order_value)}
                        </td>
                        <td style={{ textAlign: 'right', fontWeight: 800, color: '#047857', whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                          {formatBRL(ord.commission)}
                        </td>
                        <td style={{ textAlign: 'center' }}>
                          <span style={{
                            display: 'inline-block',
                            padding: '0.14rem 0.5rem',
                            borderRadius: '999px',
                            fontSize: '0.71rem',
                            fontWeight: 700,
                            background: isDone ? '#ecfdf5' : '#fffbeb',
                            color: isDone ? '#047857' : '#b45309',
                          }}>
                            {ord.status}
                          </span>
                        </td>
                        <td style={{ fontSize: '0.78rem', color: '#475569' }}>
                          <strong>{ord.origin_channel}</strong> · {ord.origin_group}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          {byOrigin.length > 0 && (
            <div style={{ marginTop: '1rem', paddingTop: '0.85rem', borderTop: '1px solid #e2e8f0' }}>
              <div style={{ fontSize: '0.8rem', fontWeight: 700, color: '#334155', marginBottom: '0.5rem' }}>
                De onde vieram as vendas
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.55rem' }}>
                {byOrigin.map((orig) => (
                  <div
                    key={orig.origin}
                    style={{
                      padding: '0.4rem 0.7rem',
                      borderRadius: '10px',
                      background: '#f8fafc',
                      border: '1px solid #e2e8f0',
                      fontSize: '0.76rem',
                      color: '#0f172a',
                    }}
                  >
                    <strong>{orig.origin}</strong>: {orig.orders} pedido(s) ·{' '}
                    <span style={{ color: '#047857', fontWeight: 700 }}>{formatBRL(orig.commission)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Ranking: Produtos Mais Clicados / Mais Clicáveis */}
      <div className="ripply-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.9rem', flexWrap: 'wrap', gap: '0.65rem' }}>
          <div>
            <h2 style={{ margin: 0, fontSize: '0.98rem', fontWeight: 700, color: '#0f172a' }}>
              Produtos Mais Clicados e Mais Clicáveis
            </h2>
            <span style={{ fontSize: '0.74rem', color: '#64748b' }}>
              Ordenados por cliques rastreados, alcance nos grupos, desconto real e faixa de preço impulsiva
            </span>
          </div>

          <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
            {[
              { key: 'all', label: 'Todas' },
              { key: 'mercadolivre', label: 'Mercado Livre' },
              { key: 'shopee', label: 'Shopee' },
              { key: 'amazon', label: 'Amazon' },
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setStoreFilter(tab.key)}
                style={{
                  padding: '0.32rem 0.7rem',
                  borderRadius: '999px',
                  fontSize: '0.75rem',
                  fontWeight: 700,
                  border: '1px solid',
                  borderColor: storeFilter === tab.key ? '#0f172a' : '#e2e8f0',
                  background: storeFilter === tab.key ? '#0f172a' : '#ffffff',
                  color: storeFilter === tab.key ? '#ffffff' : '#475569',
                }}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {!filteredClickable.length ? (
          <p style={{ color: '#64748b', fontSize: '0.84rem', margin: 0 }}>
            Nenhuma oferta publicada encontrada para esse filtro.
          </p>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
            {filteredClickable.map((item, idx) => {
              const st = STORE_STYLES[item.store] || STORE_STYLES.mercadolivre;
              return (
                <div
                  key={item.id}
                  className="dash-offer-row"
                  style={{ padding: '0.65rem 0.75rem', border: '1px solid #f1f5f9', borderRadius: '10px' }}
                >
                  <span style={{
                    fontSize: '0.78rem',
                    fontWeight: 800,
                    color: idx < 3 ? '#b45309' : '#94a3b8',
                    width: '24px',
                    textAlign: 'center',
                    fontVariantNumeric: 'tabular-nums',
                  }}>
                    #{idx + 1}
                  </span>

                  {item.thumbnail ? (
                    <img
                      src={item.thumbnail}
                      alt=""
                      style={{ width: '48px', height: '48px', borderRadius: '8px', objectFit: 'contain', background: '#ffffff', border: '1px solid #e2e8f0', padding: '2px', flexShrink: 0 }}
                    />
                  ) : (
                    <div style={{ width: '48px', height: '48px', borderRadius: '8px', background: '#f1f5f9', flexShrink: 0 }} />
                  )}

                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: '0.84rem', fontWeight: 700, color: '#0f172a', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {item.title}
                    </div>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '0.22rem', flexWrap: 'wrap', fontSize: '0.74rem', fontVariantNumeric: 'tabular-nums' }}>
                      <span style={{ padding: '0.06rem 0.42rem', borderRadius: '4px', background: st.bg, color: st.fg, fontWeight: 700 }}>
                        {item.store_label}
                      </span>
                      <span style={{ fontWeight: 800, color: '#0f172a' }}>{formatBRL(item.price)}</span>
                      {item.original_price && item.original_price > item.price && (
                        <span style={{ color: '#94a3b8', textDecoration: 'line-through' }}>
                          {formatBRL(item.original_price)}
                        </span>
                      )}
                      {item.discount_pct > 0 && (
                        <span style={{ color: '#059669', fontWeight: 700 }}>-{item.discount_pct}% OFF</span>
                      )}
                      <span style={{
                        padding: '0.06rem 0.45rem',
                        borderRadius: '999px',
                        background: item.tracked_clicks > 0 ? '#dbeafe' : '#f1f5f9',
                        color: item.tracked_clicks > 0 ? '#1d4ed8' : '#475569',
                        fontWeight: 600,
                      }}>
                        {item.badge}
                      </span>
                    </div>
                  </div>

                  <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '0.2rem', flexShrink: 0 }}>
                    <span style={{ fontSize: '0.74rem', fontWeight: 700, color: '#334155', fontVariantNumeric: 'tabular-nums' }}>
                      {item.deliveries_count} grupos
                    </span>
                    {item.affiliate_url && (
                      <a
                        href={item.affiliate_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        style={{ fontSize: '0.74rem', fontWeight: 700, color: '#047857' }}
                      >
                        Abrir link →
                      </a>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
