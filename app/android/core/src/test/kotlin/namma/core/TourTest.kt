package namma.core

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNull

/** Tour links as the pipeline writes them (status.json, tour_url.txt) -> the Space and the tour's folder (add a room). */
class TourTest {
    @Test fun staticLink() {
        val t = Tour.parse("https://anasrazy1-namma-tour-2.static.hf.space/20261213-1711-66935a4a46c62ec6e5ef/index.html?webgl&q=low")!!
        assertEquals("anasrazy1/namma-tour-2", t.space); assertEquals("20261213-1711-66935a4a46c62ec6e5ef", t.folder)
        assertEquals("https://anasrazy1-namma-tour-2.static.hf.space/20261213-1711-66935a4a46c62ec6e5ef/", t.base)
    }

    @Test fun hubLink() {
        assertEquals(Tour("anasrazy/namma-tour", "20261031-1528-c83619ed2c647e9986fe"),
            Tour.parse("https://huggingface.co/spaces/anasrazy/namma-tour/resolve/main/20261031-1528-c83619ed2c647e9986fe/index.html"))
        assertEquals(Tour("anasrazy/namma-tour", "abc-123"), Tour.parse("https://huggingface.co/spaces/anasrazy/namma-tour/abc-123/"))
    }

    @Test fun notATour() {
        assertNull(Tour.parse("https://example.com/x/index.html"))
        assertNull(Tour.parse("https://anasrazy1-namma-tour-2.static.hf.space/index.html"))
        assertNull(Tour.parse("https://anasrazy1-namma-tour-2.static.hf.space/"))
        assertNull(Tour.parse("not a link"))
        assertNull(Tour.parse(null))
    }

    @Test fun roomPassesStartAndEndInTheBuiltPart() {
        assertEquals(6, Guide.roomPasses.size)
        assertEquals("Start in the built part", Guide.roomPasses.first().title)
        assertEquals("Back out the same doorway", Guide.roomPasses.last().title)
    }
}
