import type { SlideDef } from './Deck'
import { Close, Cover } from './Ends'
import { Sop } from './Sop'
import { ToCameras, ToLink } from './Pipeline'
import { Features } from './Features'
import { Challenges, Harder, Limits, Numbers } from './Results'

/** The whole talk, in order: ten slides. `last`: the number of extra steps inside a slide. */
export const SLIDES: SlideDef[] = [
  { id: 'start', name: 'NAMMA', tone: 'bare', hue: 'orange', el: Cover },
  { id: 'sop', name: 'How we film: the SOP', hue: 'orange', el: Sop },
  { id: 'cameras', name: 'Pipeline 1: video to cameras', last: 3, tone: 'ink', hue: 'blue', el: ToCameras },
  { id: 'room', name: 'Pipeline 2: cameras to a link', last: 2, hue: 'yellow', el: ToLink },
  { id: 'features', name: 'Places, assistant, navigation', last: 2, hue: 'green', el: Features },
  { id: 'numbers', name: 'Performance matrix', tone: 'ink', el: Numbers },
  { id: 'challenges', name: 'Challenges we solved', hue: 'orange', el: Challenges },
  { id: 'harder', name: 'The harder ones', hue: 'orange', el: Harder },
  { id: 'limits', name: 'Limits and scale', tone: 'bare', hue: 'blue', el: Limits },
  { id: 'end', name: 'The door is open', tone: 'bare', hue: 'orange', el: Close },
]
