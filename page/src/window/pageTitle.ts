import { matchPath } from 'react-router-dom'
import { databaseOfPath, paths } from '@/lib/paths'

export function pageTitle(pathname: string, templateName: string | null = null): string {
  if (pathname === '/') return 'Product systems'
  if (pathname === '/databases') return 'Databases'
  if (pathname === paths.reports()) return 'Reports'
  if (pathname === paths.brand()) return 'Brand'
  if (pathname === paths.templates()) return 'Report templates'
  if (matchPath('/templates/:id', pathname) !== null) return templateName ?? 'Report template'
  if (matchPath('/copies/:pending', pathname) !== null) return 'Copy to EcoSemantic Cloud'
  if (matchPath('/reports/:id/history', pathname) !== null) return 'Report history'
  if (matchPath('/reports/:id/versions/:seq', pathname) !== null) return 'Report version'
  if (matchPath('/reports/:id/edit', pathname) !== null) return 'Edit report'
  if (matchPath('/reports/:id', pathname) !== null) return 'Report'
  return databaseOfPath(pathname) ?? 'Not found'
}
