import { navfields } from './app.enums'

/**
 * One navigation shortcut: `[routerLink, icon, label]`.
 * Typed explicitly (prompt 04, cluster D) so the derived nav model in
 * `core/nav.service.ts` and every consumer get precise types instead of
 * `string[]`.
 *
 * Each map is typed with a *literal-key* union (not `Record<string, …>`)
 * because `noPropertyAccessFromIndexSignature` is on and templates
 * dot-access entries like `other_shortcuts.messages[0]`.
 */
export type NavShortcut = [path: string, icon: string, label: string];

export type ScheduleShortcutKey = 'schedule' | 'create' | 'updates' | 'logbook';
export const schedule_shortcuts: Record<ScheduleShortcutKey, NavShortcut> = {
    'schedule': ["/schedules/schedule/.", "calendar-day", navfields.schedule],
    'create': ["/schedules/create-schedule/.", "calendar-plus", navfields.create],            
    'updates': ["/schedules/automated-updates/.", "arrows-rotate", navfields.updates],
    'logbook': ["/schedules/event-log/.", "clipboard", navfields.logbook],        
};

export type RunsheetsShortcutKey = 'sheets' | 'new';
export const runsheet_shortcuts: Record<RunsheetsShortcutKey, NavShortcut> = {
    'sheets': ["/experiments/sheets/.", "file-lines", navfields.sheets],
    'new': ["/experiments/new-sheet/.", "file-circle-plus", navfields.new],                 
};

export type FacilitiesShortcutKey = 'overview' | 'categories' | 'tools' | 'operators' | 'qualifications' | 'materials';
export const facilities_shortcuts: Record<FacilitiesShortcutKey, NavShortcut> = {
    'overview': ["/facilities/facilities-overview/.", "magnifying-glass", navfields.overview],
    'categories': ["/facilities/categories-recipes/.", "folder", navfields.categories],                
    'tools': ["/facilities/equipment/.", "gear", navfields.tools], 
    'operators': ["/facilities/operators/.", "helmet-safety", navfields.operators],
    'qualifications': ["/facilities/qualifications/.", "circle-check", navfields.qualifications],            
    'materials': ["/facilities/materials/.", "boxes-stacked", navfields.materials], 
};

export type ProfileShortcutKey = 'gallery' | 'profile' | 'administration';
export const profiles_shortcuts: Record<ProfileShortcutKey, NavShortcut> = {
    'gallery': ["/profile-gallery/.", "address-book", navfields.gallery],
    'profile': ["/profile-settings/.", "id-badge", navfields.profile],                 
    'administration': ["/profile-administration/.", "users-gear", navfields.administration],     
};

export type GlobalShortcutKey = 'guide' | 'reporting' | 'globalsettings';
export const global_shortcuts: Record<GlobalShortcutKey, NavShortcut> = {
    'guide': ["/user-guide/.", "circle-info", navfields.guide],
    'reporting': ["/data-reporting/.", "chart-pie", navfields.reporting],                 
    'globalsettings': ["/global-settings/.", "sliders", navfields.globalsettings],    
};

export type OtherShortcutKey = 'main' | 'backups' | 'error' | 'messages';
export const other_shortcuts: Record<OtherShortcutKey, NavShortcut> = {     
    'main': ["/.", "home", navfields.main],        
    'backups': ["/.", "database", navfields.backups],     
    'error': ["/error/.", "triangle-exclamation", navfields.error], 
    'messages': ["/messages/.", "message", navfields.messages],          
};