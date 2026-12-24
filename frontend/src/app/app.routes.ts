import { Routes } from '@angular/router';

import { SharedBackupsComponent } from './shared/backups/backups.component';
import { ErrorComponent } from './shared/error/error.component';
import { MainComponent } from './shared/main/main.component';
import { ProfileSettingsComponent } from './shared/profile-settings/profile-settings.component';
import { ListProfilesComponent } from './shared/list-profiles/list-profiles.component';
import { ProfileAdministrationComponent } from './shared/profile-administration/profile-administration.component';
import { GlobalSettingsComponent } from './shared/global-settings/global-settings.component';
import { UserGuideComponent } from './shared/user-guide/user-guide.component';
import { DataReportingComponent } from './shared/data-reporting/data-reporting.component';
import { MessagesComponent } from './shared/messages/messages.component';

import { routefields } from './app.enums'

let azura: string = 'AZURA - '

let facilities_overview: string = $localize`Facilities overview`;
let categories: string = $localize`Categories & recipes`;
let materials: string = $localize`Materials`;
let tools: string = $localize`Equipment`;
let operators: string = $localize`Operators`;
let qualifications: string = $localize`Qualifications`;
let backups: string = $localize`Backups`;

let sheets: string = $localize`Experiment sheets`;
let newsheet: string = $localize`New experiment sheet`;
let sheet: string = $localize`Experiment sheet`;

let create: string = $localize`Create schedule`;
let automation: string = $localize`Automation`;
let schedule: string = $localize`Schedule`;
let timeline: string = $localize`Timeline`;
let logbook: string = $localize`Logbook`;

const appRoutes: Routes = [

    { path: '', title: azura + 'Home', component: MainComponent },
    { path: 'profile-settings/.', title: azura + routefields.profile, component: ProfileSettingsComponent },
    { path: 'profile-gallery/.', title: azura + routefields.gallery, component: ListProfilesComponent },
    { path: 'profile-administration/.', title: azura + routefields.administration, component: ProfileAdministrationComponent },
    { path: 'global-settings/.', title: azura + routefields.global, component: GlobalSettingsComponent },
    { path: 'user-guide/.', title: azura + routefields.guide, component: UserGuideComponent },
    { path: 'user-guide/:id/.', title: azura + routefields.guide, component: UserGuideComponent },
    { path: 'data-reporting/.', title: azura + routefields.reporting, component: DataReportingComponent },
    { path: 'profile-backups/.', title: azura + routefields.backups, component: SharedBackupsComponent },
    { path: 'messages/.', title: azura + routefields.messages, component: MessagesComponent },    

    { path: 'facilities/facilities-overview/.', title: azura + facilities_overview,
      loadComponent: () => import('./resources/list-resources/list-resources.component').then(mod => mod.ListResourcesComponent),
    },                   
    { path: 'facilities/categories-recipes/.', title: azura + categories,
      loadComponent: () => import('./resources/processes/processes.component').then(mod => mod.ProcessesComponent),
    },  
    { path: 'facilities/materials/.', title: azura + materials,
      loadComponent: () => import('./resources/samples/samples.component').then(mod => mod.SamplesComponent),
    },  
    { path: 'facilities/equipment/.', title: azura + tools,
      loadComponent: () => import('./resources/tools/tools.component').then(mod => mod.ToolsComponent),
    },  
    { path: 'facilities/operators/.', title: azura + operators,
      loadComponent: () => import('./resources/operators/operators.component').then(mod => mod.OperatorsComponent),
    },  
    { path: 'facilities/qualifications/.', title: azura + qualifications,
      loadComponent: () => import('./resources/qualifications/qualifications.component').then(mod => mod.QualificationsComponent),
    },
    { path: 'facilities/backups/.', title: azura + backups,
      loadComponent: () => import('./resources/backups/backups.component').then(mod => mod.ResourcesBackupsComponent),
    },    

    { path: 'experiments/sheets/.', title: azura + sheets,
      loadComponent: () => import('./runsheets/list-runsheets/list-runsheets.component').then(mod => mod.ListRunsheetsComponent),
    }, 
    { path: 'experiments/sheets/:id/.', title: azura + sheets,
      loadComponent: () => import('./runsheets/list-runsheets/list-runsheets.component').then(mod => mod.ListRunsheetsComponent),
    }, 
    { path: 'experiments/new-sheet/.', title: azura + newsheet,
      loadComponent: () => import('./runsheets/new-runsheet/new-runsheet.component').then(mod => mod.NewRunsheetComponent),
    }, 
    { path: 'experiments/sheet/:id/.', title: azura + sheet,
      loadComponent: () => import('./runsheets/view-runsheet/view-runsheet.component').then(mod => mod.ViewRunsheetComponent),
    },                 
    { path: 'experiments/backups/.', title: azura + backups,
      loadComponent: () => import('./runsheets/backups/backups.component').then(mod => mod.RunsheetsBackupsComponent),
    },     
    
    { path: 'schedules/create-schedule/.', title: azura + create,
      loadComponent: () => import('./scheduling/create-schedule/create-schedule.component').then(mod => mod.CreateScheduleComponent),
    }, 
    { path: 'schedules/automated-updates/.', title: azura + automation,
      loadComponent: () => import('./scheduling/automatic-update/automatic-update.component').then(mod => mod.AutomaticUpdateComponent),
    }, 
    { path: 'schedules/schedule/.', title: azura + schedule,
      loadComponent: () => import('./scheduling/scheduling-master/scheduling-master.component').then(mod => mod.SchedulingMasterComponent),
    }, 
    { path: 'schedules/schedule/:id/.', title: azura + schedule,
      loadComponent: () => import('./scheduling/scheduling-master/scheduling-master.component').then(mod => mod.SchedulingMasterComponent),
    }, 
    { path: 'schedules/timeline/.', title: azura + timeline,
      loadComponent: () => import('./scheduling/timeline-master/timeline-master.component').then(mod => mod.TimelineMasterComponent),
    }, 
    { path: 'schedules/timeline/:id/.', title: azura + timeline,
      loadComponent: () => import('./scheduling/timeline-master/timeline-master.component').then(mod => mod.TimelineMasterComponent),
    }, 
    { path: 'schedules/event-log/.', title: azura + logbook,
      loadComponent: () => import('./scheduling/eventlog/eventlog.component').then(mod => mod.EventlogComponent),
    },                         

    { path: '**', title: azura + routefields.error, component: ErrorComponent },

];

/**
 * Angular 22's SSR/prerender pipeline matches request URLs through the WHATWG URL
 * parser, which normalises away the trailing `.` segment that this app's dot-route
 * convention relies on (e.g. `/messages/.` normalises to `/messages`). The normalised
 * URL then lands on an intermediate route-tree node without metadata, so prerendering
 * fails with "The content returned was empty" (or, when the `**` wildcard absorbs it,
 * silently prerenders the error component instead of the real page).
 *
 * Dot-less mirror routes — identical components/titles, inserted before the wildcard —
 * let the normalised URLs still resolve to the correct component during server-side
 * rendering and prerendering. In the browser, dotted URLs keep matching their original
 * dotted routes first (the mirrors never match a path containing a `.` segment), so the
 * external URL convention served by the backend is unchanged.
 */
function dotlessMirror(route: Routes[number]): Routes[number] | undefined {
    if (typeof route.path !== 'string' || !route.path.endsWith('/.')) {
        return undefined;
    }
    return { ...route, path: route.path.slice(0, -'/.'.length) };
}

const wildcardRoute = appRoutes.find((route) => route.path === '**');
const staticRoutes = appRoutes.filter((route) => route.path !== '**');
const mirrorRoutes = staticRoutes
    .map(dotlessMirror)
    .filter((route): route is Routes[number] => route !== undefined);

export const routes: Routes = [...staticRoutes, ...mirrorRoutes, ...(wildcardRoute ? [wildcardRoute] : [])];
