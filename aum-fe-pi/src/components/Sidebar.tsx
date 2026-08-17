import { NavLink } from 'react-router-dom'
import { useT } from '../i18n'
import { API_BASE } from '../api/client'
import styles from './Sidebar.module.css'

interface Props {
  collapsed: boolean
  onToggle: () => void
  version?: string
}

const ICONS: Record<string, React.ReactNode> = {
  overview: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M12 3a9 9 0 1 0 9 9" strokeLinecap="round" />
      <path d="M12 12l4-4" strokeLinecap="round" />
      <path d="M12 3v9h9" strokeLinecap="round" />
    </svg>
  ),
  services: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  ),
  statistics: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M4 20V10" strokeLinecap="round" />
      <path d="M10 20V4" strokeLinecap="round" />
      <path d="M16 20v-7" strokeLinecap="round" />
      <path d="M22 20H2" strokeLinecap="round" />
    </svg>
  ),
  alerts: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M13.7 21a2 2 0 0 1-3.4 0" strokeLinecap="round" />
    </svg>
  ),
  settings: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.2a1.7 1.7 0 0 0-1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.2a1.7 1.7 0 0 0 1.5-1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.2a1.7 1.7 0 0 0 1 1.5h.1a1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1h.2a2 2 0 1 1 0 4h-.2a1.7 1.7 0 0 0-1.5 1Z" />
    </svg>
  ),
  help: (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="12" cy="12" r="9" />
      <path d="M9.1 9a3 3 0 0 1 5.8 1c0 2-3 2.5-3 4" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="12" cy="17.2" r=".6" fill="currentColor" />
    </svg>
  ),
}

const ITEMS = [
  { to: '/', key: 'nav.overview', icon: 'overview', end: true },
  { to: '/services', key: 'nav.services', icon: 'services' },
  { to: '/statistics', key: 'nav.statistics', icon: 'statistics' },
  { to: '/alerts', key: 'nav.alerts', icon: 'alerts' },
  { to: '/settings', key: 'nav.settings', icon: 'settings' },
  { to: '/help', key: 'nav.help', icon: 'help' },
]

export function Sidebar({ collapsed, onToggle, version }: Props) {
  const t = useT()
  return (
    <aside className={`${styles.sidebar} ${collapsed ? styles.collapsed : ''}`}>
      <div className={styles.brand}>
        <span className={styles.logo}>
          <svg width="20" height="20" viewBox="0 0 32 32">
            <rect width="32" height="32" rx="7" fill="currentColor" opacity="0.9" />
            <rect x="7" y="16" width="4" height="9" rx="1.2" fill="#fff" opacity=".85" />
            <rect x="14" y="9" width="4" height="16" rx="1.2" fill="#fff" opacity="1" />
            <rect x="21" y="12" width="4" height="13" rx="1.2" fill="#fff" opacity=".7" />
          </svg>
        </span>
        {!collapsed && (
          <span className={styles.brandText}>
            <span className={styles.name}>AI Usage Monitor</span>
            {version && <span className={styles.version}>v{version}</span>}
          </span>
        )}
      </div>

      <nav className={styles.nav}>
        {ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            title={t(item.key)}
            className={({ isActive }) =>
              `${styles.navItem} ${isActive ? styles.active : ''}`
            }
          >
            {ICONS[item.icon]}
            {!collapsed && <span>{t(item.key)}</span>}
          </NavLink>
        ))}
      </nav>

      <div className={styles.footer}>
        {!collapsed && (
          <div className={styles.addr} title={API_BASE}>
            {API_BASE.replace(/^https?:\/\//, '')}
          </div>
        )}
        <button className={styles.collapseBtn} onClick={onToggle} title={collapsed ? t('nav.overview') : ''}>
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            {collapsed ? (
              <path d="M9 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
            ) : (
              <path d="M15 6l-6 6 6 6" strokeLinecap="round" strokeLinejoin="round" />
            )}
          </svg>
        </button>
      </div>
    </aside>
  )
}