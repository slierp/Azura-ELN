import { navfields } from './app.enums'

export const schedule_shortcuts = {
    'schedule': ["/schedules/schedule/.", "calendar-day", navfields.schedule],
    'create': ["/schedules/create-schedule/.", "calendar-plus", navfields.create],            
    'updates': ["/schedules/automated-updates/.", "arrows-rotate", navfields.updates],
    'logbook': ["/schedules/event-log/.", "clipboard", navfields.logbook],        
};

export const runsheet_shortcuts = {
    'sheets': ["/experiments/sheets/.", "file-lines", navfields.sheets],
    'new': ["/experiments/new-sheet/.", "file-circle-plus", navfields.new],                 
};

export const facilities_shortcuts = {
    'overview': ["/facilities/facilities-overview/.", "magnifying-glass", navfields.overview],
    'categories': ["/facilities/categories-recipes/.", "folder", navfields.categories],                
    'tools': ["/facilities/equipment/.", "gear", navfields.tools], 
    'operators': ["/facilities/operators/.", "helmet-safety", navfields.operators],
    'qualifications': ["/facilities/qualifications/.", "circle-check", navfields.qualifications],            
    'materials': ["/facilities/materials/.", "boxes-stacked", navfields.materials], 
};

export const profiles_shortcuts = {
    'gallery': ["/profile-gallery/.", "address-book", navfields.gallery],
    'profile': ["/profile-settings/.", "id-badge", navfields.profile],                 
    'administration': ["/profile-administration/.", "users-gear", navfields.administration],     
};

export const global_shortcuts = {
    'guide': ["/user-guide/.", "circle-info", navfields.guide],
    'reporting': ["/data-reporting/.", "chart-pie", navfields.reporting],                 
    'globalsettings': ["/global-settings/.", "sliders", navfields.globalsettings],    
};

export const other_shortcuts = {     
    'main': ["/.", "home", navfields.main],        
    'backups': ["/.", "database", navfields.backups],     
    'error': ["/error/.", "triangle-exclamation", navfields.error], 
    'messages': ["/messages/.", "message", navfields.messages],          
};