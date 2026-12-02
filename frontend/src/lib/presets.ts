import type { Source } from "./types";

export interface Preset {
  id: string;
  label: string;
  source: Source;
  text: string;
}

export const PRESETS: Preset[] = [
  {
    id: "sample1",
    label: "Sample 1 · messy legit",
    source: "email",
    text: "fwd: hi!! got your contact from a friend. we run a 40-person logistics startup called FreightPulse (freightpulse.com) and our ops team is drowning in manual whatsapp orders. can we hop on a call this week? need to fix this before Q1. - Neha, neha@freightpulse.com",
  },
  {
    id: "sample2",
    label: "Sample 2 · free email",
    source: "dm",
    text: "hey do u guys build custom ai agents? we might need one for our clinic soon, let me know pricing. reach me at doc.rahul99@gmail.com",
  },
  {
    id: "spam",
    label: "Spam example",
    source: "form",
    text: "BUY CHEAP FOLLOWERS NOW CLICK HERE!!!",
  },
];