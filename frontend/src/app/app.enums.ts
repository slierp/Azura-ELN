function capitalizeFirstLetter(str: string): string {
  return str.charAt(0).toUpperCase() + str.slice(1);
}

export const priorities: string[] = [$localize`Low`, $localize`Normal`, $localize`High`]

export const routefields = {
  'profile': $localize`Profile settings`,
  'gallery': $localize`Profile gallery`,
  'administration': $localize`Profile administration`,
  'global': $localize`Settings`,
  'guide': $localize`Guide`,
  'reporting': $localize`Reporting`,
  'error': $localize`Error`,
  'backups': $localize`Backups`,
  'messages': $localize`Messages`,  
};

export const extrafields = {
  'logo': $localize`Logo`,
  'logout': $localize`Logout`,
  'version': $localize`Version`,  
  'expired': $localize`Login session has expired`,
  'expired_s': $localize`Expired`,  
};

export const privileges = {
  'staff': $localize`Controller access rights are required`,
  'admin': $localize`Admininistrator access rights are required`,
};

export const apiresponses = {
  'save_success': $localize`Data was saved`,
  'save_fail': $localize`Data save failed`,
  'read_fail': $localize`Could not access data`,
  'loading': $localize`Loading data`,
  'send_success': $localize`Message sent`,
  'send_fail': $localize`Message sending failed`,
  'clear_success': $localize`Data was deleted`,
  'clear_fail': $localize`Error while deleting data`,
  'update_success': $localize`Schedule update has started`,
  'update_fail': $localize`Error while starting update`,
  'stop_success': $localize`Stop signal was sent`,
  'create_success': $localize`Schedule creation has started`,
  'create_fail': $localize`Error while starting`,
  'noresponse': $localize`No response from server`,
  'backup_success': $localize`Backup restore operation has started`,
  'backup_fail': $localize`Error while starting restore from backup`,
};

export const buttonfields = {
  'edit': $localize`Edit`,
  'save': $localize`Save data`,
  'cancel': $localize`Cancel`,
  'refresh': $localize`Reload data`,
  'submit': $localize`Submit`,
  'add': $localize`Add`,
  'select': $localize`Select`,
  'delete': $localize`Delete`,
  'confirm': $localize`Confirm`,
  'reset': $localize`Reset`,
  'selectall': $localize`All`,
  'deselectall': $localize`None`,
  'start': $localize`Start`,
  'stop': $localize`Stop`,
  'customize': $localize`Customize`,
  'note': $localize`Note`,
  'write': $localize`Write message`,
  'check': $localize`Check messages`,
  'send': $localize`Send`,
  'export': $localize`Export`,
  'upload': $localize`Upload`,
  'up': $localize`Go up`,
  'back': $localize`Go back`,
  'copy': $localize`Copy`,  
  'paste': $localize`Paste`,       
  'erase': $localize`Erase`,   
  'close': $localize`Close`,   
};

export const headerfields = {
  'code': $localize`Code`,
  'prefix': $localize`Prefix`,
  'title': $localize`Title`,
  'owner': $localize`Owner`,
  'state': $localize`State`,
  'priority': $localize`Priority`,
  'budget': $localize`Budget code`,
  'others': $localize`Others`,
  'earliest': $localize`Earliest start`,
  'completion': $localize`Desired completion`,
  'created': $localize`Created`,
  'last': $localize`Last update`,
  'description': $localize`Description`,
  'file_server': $localize`File server link`,
  'files': $localize`Files`,
};

export const days = {
  'mon': capitalizeFirstLetter($localize`Monday`),
  'tue': capitalizeFirstLetter($localize`Tuesday`),
  'wed': capitalizeFirstLetter($localize`Wednesday`),
  'thu': capitalizeFirstLetter($localize`Thursday`),
  'fri': capitalizeFirstLetter($localize`Friday`),
  'sat': capitalizeFirstLetter($localize`Saturday`),
  'sun': capitalizeFirstLetter($localize`Sunday`),
};

export const days_s = {
  'mon': days['mon'].charAt(0),
  'tue': days['tue'].charAt(0),
  'wed': days['wed'].charAt(0),
  'thu': days['thu'].charAt(0),
  'fri': days['fri'].charAt(0),
  'sat': days['sat'].charAt(0),
  'sun': days['sun'].charAt(0),
};

export const months = {
  'jan': capitalizeFirstLetter($localize`January`),
  'feb': capitalizeFirstLetter($localize`February`),
  'mar': capitalizeFirstLetter($localize`March`),
  'apr': capitalizeFirstLetter($localize`April`),
  'may': capitalizeFirstLetter($localize`May`),
  'jun': capitalizeFirstLetter($localize`June`),
  'jul': capitalizeFirstLetter($localize`July`),
  'aug': capitalizeFirstLetter($localize`August`),
  'sep': capitalizeFirstLetter($localize`September`),
  'oct': capitalizeFirstLetter($localize`October`),
  'nov': capitalizeFirstLetter($localize`November`),
  'dec': capitalizeFirstLetter($localize`December`),
};

export const tooltips = {
  'back': $localize`Back to main page`,
  'expiration': $localize`Expiration time for login credentials`,
};

/**
 * App-shell strings (prompt 06): skip link, drawer/hamburger/rail controls,
 * the session chip's demo label and the expired-session redirect action.
 */
export const shellfields = {
  'skip': $localize`Skip to content`,
  'menu': $localize`Menu`,
  'breadcrumb': $localize`Breadcrumb`,
  'navigation': $localize`Navigation`,
  'collapse': $localize`Collapse navigation`,
  'expand': $localize`Expand navigation`,
  'more': $localize`More options`,
  'demo_session': $localize`Demo session`,
  'portal': $localize`Continue to login`,
};

export const navfields = {
  'back': $localize`Back to main page`,
  'experiments': $localize`Experiments`,
  'sheets': $localize`Experiment sheets`,
  'new': $localize`New sheet`,
  'archive': $localize`Archive`,
  'schedules': $localize`Schedules`,
  'schedule': $localize`Live schedule`,
  'manage': $localize`Manage`,
  'create': $localize`Create schedule`,
  'updates': $localize`Updates`,
  'logbook': $localize`Logbook`,
  'resources': $localize`Facilities`,
  'overview': $localize`Facilities overview`,
  'overview_s': $localize`Overview`,
  'categories': $localize`Categories`,
  'materials': $localize`Materials`,
  'tools': $localize`Equipment`,
  'operators': $localize`Operators`,
  'qualifications': $localize`Qualifications`,
  'backups': $localize`Backups`,
  'profiles': $localize`Profiles`,
  'gallery': $localize`Profile gallery`,
  'profile': $localize`Profile`,
  'administration': $localize`Administration`,
  'global': $localize`Global`,
  'globalsettings': $localize`Global settings`,
  'globalsettings_s': $localize`Settings`,
  'reporting': $localize`Data reporting`,
  'reporting_s': $localize`Reporting`,
  'guide': $localize`User guide`,
  'guide_s': $localize`Guide`,
  'error': $localize`Error`,
  'general_s': $localize`General`,
  'general': $localize`General information`,
  'export': $localize`Export`,
  'timeline': $localize`Live timeline`,
  'messages': $localize`Messages`,  
  'logout': $localize`Logout`,  
  'main': $localize`Main page`,   
};

export const languages = {
  'languages':  $localize`Languages`,
  'en': 'English',
  'nl': 'Nederlands',
  'de': 'Deutsch',
  'fr': 'Français',
  'it': 'Italiano',
  'es': 'Español',
  'pt': 'Português',
};
