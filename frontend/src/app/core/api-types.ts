// Prompt 04, cluster G: shared HTTP payload types for the service cores.
//
// Reactive-form payloads (`getRawValue()` dicts) and the small id maps the
// delete endpoints take. `Record<string, unknown>` is the honest type for a
// heterogeneous dict — the backend serializers accept one. (Previously
// `formData: any` on ~40 service methods.)
export type FormPayload = Record<string, unknown>;