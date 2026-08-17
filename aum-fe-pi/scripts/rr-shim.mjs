/**
 * ESM bridge for react-router-dom (CJS) so vite's SSR module runner never has
 * to evaluate the CJS file itself. Node's native require handles CJS interop.
 * Only used by scripts/verify-ssr.mjs via resolve.alias.
 */
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)
const rr = require('react-router-dom')

export const MemoryRouter = rr.MemoryRouter
export const HashRouter = rr.HashRouter
export const BrowserRouter = rr.BrowserRouter
export const Routes = rr.Routes
export const Route = rr.Route
export const Navigate = rr.Navigate
export const useNavigate = rr.useNavigate
export const useParams = rr.useParams
export const useLocation = rr.useLocation
export const Link = rr.Link
export const NavLink = rr.NavLink
export const Outlet = rr.Outlet
