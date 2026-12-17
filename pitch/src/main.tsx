import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { Tour } from './tour/Tour'
import { Deck } from './deck/Deck'
import { SLIDES } from './deck/slides'
import './deck/deck.css'

// ?capture=tour: the demo alone, for scripts/film.mjs
const solo = new URLSearchParams(location.search).get('capture') === 'tour'
createRoot(document.getElementById('root')!).render(<StrictMode>{solo ? <div id="example"><Tour /></div> : <Deck slides={SLIDES} />}</StrictMode>)
