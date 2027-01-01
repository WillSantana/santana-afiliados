import React, { useState } from 'react';
import Navbar from '../components/Navbar';
import { Icon } from '../components/Icons';

const SIDEBAR_ITEMS = [
  { id: 'dashboard', label: 'Início', icon: 'zap' },
  { id: 'orders', label: 'Pedidos e cliques', icon: 'trendingUp' },
  { id: 'automation', label: 'Enviar ofertas', icon: 'automation' },
  { id: 'publications', label: 'Grupos e envios', icon: 'whatsapp' },
  { id: 'affiliates', label: 'Links afiliados', icon: 'link' },
  { id: 'catalog', label: 'Produtos e catálogo', icon: 'catalog' },
];

export default function MainLayout({ children, activeTab, setActiveTab }) {
  const [collapsed, setCollapsed] = useState(() => {
    try {
      return localStorage.getItem('sidebar_collapsed') === '1';
    } catch {
      return false;
    }
  });

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem('sidebar_collapsed', next ? '1' : '0');
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  return (
    <div className={`app-shell ${collapsed ? 'is-sidebar-collapsed' : ''}`}>
      {/* Sidebar fixa de ponta a ponta no Desktop */}
      <aside className="app-sidebar" aria-label="Menu principal">
        <div className="sidebar-brand">
          <div className="sidebar-logo-mark">
            <Icon name="zap" size={18} color="#ffffff" />
          </div>
          {!collapsed && (
            <div className="sidebar-brand-text">
              <div className="sidebar-brand-name">
                Santana<span>Afiliados</span>
              </div>
              <div className="sidebar-brand-badge">
                <span className="sidebar-live-dot" />
                Central Pro
              </div>
            </div>
          )}
          <button
            type="button"
            className="sidebar-collapse-btn"
            onClick={toggleCollapsed}
            title={collapsed ? 'Expandir menu lateral' : 'Recolher menu lateral'}
            aria-label={collapsed ? 'Expandir menu lateral' : 'Recolher menu lateral'}
          >
            {collapsed ? '»' : '«'}
          </button>
        </div>

        {!collapsed && <div className="sidebar-section-label">Navegação</div>}

        <nav className="sidebar-nav">
          {SIDEBAR_ITEMS.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                className={`sidebar-nav-item ${isActive ? 'active' : ''}`}
                onClick={() => setActiveTab(item.id)}
                title={collapsed ? item.label : undefined}
              >
                <Icon name={item.icon} size={18} />
                {!collapsed && <span>{item.label}</span>}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          <div className="sidebar-user-card" title={collapsed ? 'Wilson Santana · Automação Multi-Loja' : undefined}>
            <div className="sidebar-user-avatar">W</div>
            {!collapsed && (
              <div className="sidebar-user-meta">
                <div className="sidebar-user-name">Wilson Santana</div>
                <div className="sidebar-user-sub">Automação Multi-Loja</div>
              </div>
            )}
          </div>
        </div>
      </aside>

      {/* Conteúdo principal + Navbar responsiva (Mobile/Tablet) */}
      <div className="app-main-wrap">
        <div className="mobile-only-navbar">
          <Navbar activeTab={activeTab} setActiveTab={setActiveTab} />
        </div>

        <main className="main-content">
          <div className="layout-container">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
