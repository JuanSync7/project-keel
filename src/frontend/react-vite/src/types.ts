// The REST answer's `ThingOut` (api/rest_fastapi/openapi.json), copied by hand.
// `value` is held to 32 bits there, so a JavaScript number carries it exactly.
// In a real project, GENERATE these from that document.
export interface Thing {
  readonly name: string
  readonly value: number
}
