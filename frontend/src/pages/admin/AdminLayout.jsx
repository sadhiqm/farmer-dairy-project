import React, { useEffect, useState } from 'react';
import { NavLink, Outlet, useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { hasPasswordWarning, PASSWORD_CHANGED_EVENT } from '../../lib/accountRules';
import {
  HomeIcon, UsersIcon, MilkIcon, CalendarIcon,
  ShieldCheckIcon, LogOutIcon, SMSIcon, TrendingUpIcon, KeyIcon
} from '../../components/Icons';

// Exactly structured navigation with SMS Notifications as the LAST ITEM
export const ADMIN_MENU = [
  { to: "/admin", label: "Dashboard", icon: HomeIcon, end: true },
  { to: "/admin/farmers", label: "Farmer Management", icon: UsersIcon },
  { to: "/admin/milk", label: "Milk Collection", icon: MilkIcon },
  { to: "/admin/rates", label: "Rates & Pricing", icon: TrendingUpIcon },
  { to: "/admin/payments", label: "Payments & Settlements", icon: ShieldCheckIcon },
  { to: "/admin/cattle", label: "Cattle Care & Camps", icon: CalendarIcon },
  { to: "/admin/reports", label: "Reports & Analytics", icon: TrendingUpIcon },
  { to: "/admin/sms", label: "SMS Notifications", icon: SMSIcon },
  // Staff logins. Supervisors cannot manage users, so for them this page only changes their own password.
  { to: "/admin/users", label: "Users & Access", supervisorLabel: "My Password", icon: KeyIcon }
];

// Old cached profiles have no admin_role: treat them as administrators until /auth/me refreshes it.
export const visibleMenu = (user) => {
  const isAdministrator = (user?.admin_role || 'admin') === 'admin';
  return ADMIN_MENU.map((m) => (!isAdministrator && m.supervisorLabel ? { ...m, label: m.supervisorLabel } : m));
};

export function AdminLayout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const menu = visibleMenu(user);
  // Reminder to replace a default/weak password ("Later" hides it until the next page load).
  const [pwWarning, setPwWarning] = useState(hasPasswordWarning);
  useEffect(() => {
    const hide = () => setPwWarning(false);
    window.addEventListener(PASSWORD_CHANGED_EVENT, hide);
    return () => window.removeEventListener(PASSWORD_CHANGED_EVENT, hide);
  }, []);

  const currentSection = menu.find((m) => (m.end ? location.pathname === m.to : location.pathname.startsWith(m.to)))
    || menu[0];

  // Close the drawer on navigation and on Escape; stop the page scrolling behind the open drawer.
  useEffect(() => { setSidebarOpen(false); }, [location.pathname]);
  useEffect(() => {
    if (!sidebarOpen) return undefined;
    const onKey = (e) => { if (e.key === 'Escape') setSidebarOpen(false); };
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', onKey);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.removeEventListener('keydown', onKey);
    };
  }, [sidebarOpen]);

  const handleLogout = () => {
    logout();
    navigate('/');
  };

  return (
    <div style={{ display: 'flex', minHeight: '100vh', backgroundColor: 'var(--bg-page)' }}>
      {/* Mobile Sidebar Overlay */}
      {sidebarOpen && (
        <div
          className="admin-overlay"
          style={{
            position: 'fixed',
            inset: 0,
            backgroundColor: 'rgba(0,0,0,0.5)',
            zIndex: 45
          }}
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* Sidebar (drawer below 1024px, fixed column above) */}
      <aside
        id="admin-sidebar"
        style={{
          width: 260,
          maxWidth: '85vw',
          backgroundColor: '#FFFFFF',
          borderRight: '1px solid var(--border)',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          position: 'fixed',
          top: 0,
          bottom: 0,
          left: 0,
          zIndex: 50,
          overflowY: 'auto',
          transform: sidebarOpen ? 'translateX(0)' : 'translateX(-100%)',
          transition: 'transform 0.25s ease'
        }}
        className="admin-sidebar"
        aria-label="Admin navigation"
      >
        <div>
          {/* Cooperative Header */}
          <div style={{
            padding: '1.25rem 1rem',
            borderBottom: '1px solid var(--border)',
            backgroundColor: 'var(--primary)',
            color: '#FFFFFF'
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <div style={{
                width: 36,
                height: 36,
                borderRadius: 8,
                backgroundColor: 'rgba(255,255,255,0.2)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                flexShrink: 0
              }}>
                <MilkIcon size={20} />
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ fontSize: '1.05rem', fontWeight: 800, lineHeight: 1.1 }}>DairySathi</div>
                <div style={{ fontSize: '0.72rem', color: 'var(--accent)', fontWeight: 600 }}>
                  Cooperative Admin
                </div>
              </div>
              <button
                onClick={() => setSidebarOpen(false)}
                className="touch-target admin-drawer-close"
                style={{ color: '#FFFFFF', fontSize: '1.4rem', lineHeight: 1, padding: '0.25rem' }}
                aria-label="Close navigation menu"
              >
                ×
              </button>
            </div>
            <div style={{
              marginTop: '0.75rem',
              padding: '0.35rem 0.5rem',
              backgroundColor: 'rgba(0,0,0,0.15)',
              borderRadius: 6,
              fontSize: '0.75rem'
            }}>
              <strong>{user?.cooperative?.name}</strong>
              <div style={{ opacity: 0.85 }}>Code: {user?.cooperative?.code}</div>
            </div>
          </div>

          {/* Navigation Items (SMS Notifications is LAST) */}
          <nav style={{ padding: '0.75rem 0.5rem', display: 'flex', flexDirection: 'column', gap: '0.2rem' }}>
            {menu.map((item) => {
              const IconComp = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  style={({ isActive }) => ({
                    display: 'flex',
                    alignItems: 'center',
                    gap: '0.75rem',
                    padding: '0.65rem 0.85rem',
                    minHeight: 44,
                    borderRadius: 'var(--radius-sm)',
                    fontSize: '0.88rem',
                    fontWeight: isActive ? 700 : 500,
                    color: isActive ? 'var(--primary)' : 'var(--text-main)',
                    backgroundColor: isActive ? 'var(--primary-light)' : 'transparent',
                    textDecoration: 'none',
                    transition: 'all 0.15s ease'
                  })}
                >
                  <IconComp size={18} color="currentColor" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Admin Footer & Logout */}
        <div style={{ padding: '1rem', borderTop: '1px solid var(--border)' }}>
          <div style={{ fontSize: '0.82rem', fontWeight: 700, color: 'var(--text-main)' }}>
            {user?.name || "Administrator"}
          </div>
          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>
            Cooperative Administrator
          </div>
          <button
            onClick={handleLogout}
            className="btn btn-outline touch-target"
            style={{ width: '100%', minHeight: 38, padding: '0.4rem', fontSize: '0.82rem' }}
          >
            <LogOutIcon size={16} />
            <span>Log Out</span>
          </button>
        </div>
      </aside>

      {/* Main Content Area. minWidth: 0 lets this flex column shrink to the screen, so wide
          tables scroll inside their own card instead of stretching the whole page. */}
      <div style={{ flex: 1, minWidth: 0, marginLeft: 0 }} className="admin-content-area">
        {/* Top Navbar */}
        <header className="admin-topbar" style={{
          backgroundColor: '#FFFFFF',
          borderBottom: '1px solid var(--border)',
          padding: '0.75rem 1.25rem',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.75rem',
          position: 'sticky',
          top: 0,
          zIndex: 40
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', minWidth: 0, flex: 1 }}>
            <button
              onClick={() => setSidebarOpen(!sidebarOpen)}
              className="touch-target mobile-menu-btn"
              style={{ padding: '0.5rem', display: 'flex', fontSize: '1.25rem', flexShrink: 0 }}
              aria-label="Open navigation menu"
              aria-expanded={sidebarOpen}
              aria-controls="admin-sidebar"
            >
              ☰
            </button>
            <div style={{ minWidth: 0 }}>
              {/* Phones/tablets: which section you are in. Desktop: the cooperative name. */}
              <div className="admin-topbar-section" style={{ fontSize: '1.05rem', fontWeight: 800, color: 'var(--primary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {currentSection.label}
              </div>
              <div className="admin-topbar-coop" style={{ fontSize: '1.05rem', fontWeight: 800, color: 'var(--primary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {user?.cooperative?.name}
              </div>
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexShrink: 0 }}>
            <span className="admin-topbar-locality" style={{ fontSize: '0.82rem', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
              Locality: <strong>{user?.cooperative?.locality || 'Shivamogga'}</strong>
            </span>
            <Link to="/" style={{ fontSize: '0.82rem', color: 'var(--primary)', fontWeight: 600, whiteSpace: 'nowrap' }}>
              Switch Portal
            </Link>
          </div>
        </header>

        {/* Nested Page Routes */}
        <main className="admin-main" style={{ padding: '1.5rem' }}>
          {pwWarning && location.pathname !== '/admin/users' && (
            <div role="alert" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem 1rem', alignItems: 'center', justifyContent: 'space-between',
              padding: '0.75rem 1rem', marginBottom: '1rem', borderRadius: 8, backgroundColor: '#fffbeb', border: '1.5px solid #fde68a', color: '#92400e', fontSize: '0.86rem' }}>
              <span><strong>You are using a default or weak password.</strong> Anyone who knows it can open the admin portal — please change it.</span>
              <span style={{ display: 'flex', gap: '0.5rem' }}>
                <Link to="/admin/users" className="btn btn-primary" style={{ minHeight: 32, padding: '0.2rem 0.75rem', fontSize: '0.8rem' }}>Change password</Link>
                <button type="button" className="btn btn-outline" style={{ minHeight: 32, padding: '0.2rem 0.75rem', fontSize: '0.8rem' }} onClick={() => setPwWarning(false)}>Later</button>
              </span>
            </div>
          )}
          <Outlet />
        </main>
      </div>

      <style>{`
        .admin-topbar-coop { display: none; }
        @media (min-width: 1024px) {
          .admin-sidebar { transform: translateX(0) !important; }
          .admin-content-area { margin-left: 260px !important; }
          .mobile-menu-btn, .admin-drawer-close, .admin-overlay { display: none !important; }
          .admin-topbar-section { display: none; }
          .admin-topbar-coop { display: block; }
        }
        @media (max-width: 767px) {
          .admin-topbar-locality { display: none; }
        }
        @media (max-width: 640px) {
          .admin-topbar { padding: 0.6rem 0.75rem !important; }
          .admin-main { padding: 1rem 0.75rem !important; }
        }
      `}</style>
    </div>
  );
}
