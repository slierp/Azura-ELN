import { navfields } from './app.enums'

/**
 * One sidebar section: `[icon, label]`.
 * Typed explicitly (prompt 04, cluster D) so the derived nav model in
 * `core/nav.service.ts` gets precise types instead of `string[]`.
 *
 * The map is typed with a *literal-key* union (not `Record<string, …>`)
 * because `noPropertyAccessFromIndexSignature` is on and templates
 * dot-access `sections.experiments` etc.
 */
export type NavSectionFields = [icon: string, label: string];

/** The five sidebar section keys, in menu order. */
export type SectionKey = 'experiments' | 'schedules' | 'resources' | 'profiles' | 'global';

export const sections: Record<SectionKey, NavSectionFields> = {
    'experiments': ["flask", navfields.experiments],
    'schedules': ["calendar-days", navfields.schedules],
    'resources': ["gears", navfields.resources],
    'profiles': ["users", navfields.profiles],
    'global': ["globe", navfields.global],                
};