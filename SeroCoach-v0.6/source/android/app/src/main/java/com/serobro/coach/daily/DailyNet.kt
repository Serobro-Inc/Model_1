package com.serobro.coach.daily

import com.serobro.coach.brain.WebParse
import com.serobro.coach.brain.WebTools
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.net.URLEncoder

/**
 * Real network services for the daily tools (same sources as sim/daily.py): wttr.in weather, Google News RSS -> BBC World
 * headlines, Nominatim -> Photon geocoding, OSRM driving route, open.er-api.com -> frankfurter.app currency (cached 1 h).
 * Uses the SSRF-guarded OkHttp client of [WebTools]. Parsers are pure functions (unit tested on samples).
 */
class DailyNet(private val client: OkHttpClient = WebTools.defaultClient()) : DailyServices {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }
    @Volatile private var ratesCache: Pair<Long, Convert.Rates>? = null

    private fun get(url: String, accept: String, ua: String = UA_APP): String {
        val req = Request.Builder().url(WebParse.checkUrl(url)).header("User-Agent", ua).header("Accept", accept).build()
        client.newCall(req).execute().use { r ->
            if (!r.isSuccessful) throw IOException("HTTP ${r.code}")
            return r.body?.string().orEmpty().take(1_500_000)
        }
    }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8")

    override fun weather(place: String, tomorrow: Boolean): Map<String, Any?> {
        val body = try { get("https://wttr.in/${enc(place).replace("+", "%20")}?format=j1", "application/json", "curl/8.0") }
        catch (e: Exception) { throw IllegalArgumentException("weather service unreachable (${e.message?.take(60)})") }
        return parseWttr(body, place, tomorrow)
    }

    override fun headlines(country: String, n: Int): List<Pair<String, String>> {
        var cc = if (Regex("[a-z]{2}").matches(country)) country.uppercase() else "US"
        if (cc == "UK") cc = "GB"
        for (u in listOf("https://news.google.com/rss?hl=en-$cc&gl=$cc&ceid=$cc:en", "https://feeds.bbci.co.uk/news/world/rss.xml")) {
            val body = runCatching { get(u, "application/rss+xml,application/xml,text/xml") }.getOrNull() ?: continue
            val out = parseRss(body, n, u.contains("bbc"))
            if (out.isNotEmpty()) return out
        }
        return emptyList()
    }

    override fun geocode(query: String, city: String, country: String): Triple<Double, Double, String> {
        val tries = ArrayList<String>()
        if (city.isNotEmpty() && !query.lowercase().contains(city.lowercase())) tries += "$query, $city"
        tries += query
        for (q in tries) {
            val cc = if (Regex("[a-z]{2}").matches(country)) "&countrycodes=" + (if (country == "uk") "gb" else country) else ""
            runCatching { parseNominatim(get("https://nominatim.openstreetmap.org/search?q=${enc(q)}&format=json&limit=1$cc", "application/json")) }.getOrNull()?.let { return it }
            runCatching { parsePhoton(get("https://photon.komoot.io/api/?q=${enc(q)}&limit=1", "application/json")) }.getOrNull()?.let { return it }
        }
        throw IllegalArgumentException("could not find \"$query\"")
    }

    override fun route(a: Triple<Double, Double, String>, b: Triple<Double, Double, String>): Pair<Double, Double>? {
        val url = "https://router.project-osrm.org/route/v1/driving/%.6f,%.6f;%.6f,%.6f?overview=false".format(java.util.Locale.US, a.second, a.first, b.second, b.first)
        val o = json.parseToJsonElement(get(url, "application/json")).jsonObject
        if ((o["code"] as? JsonPrimitive)?.contentOrNull != "Ok") return null
        val r = (o["routes"] as? JsonArray)?.firstOrNull() as? JsonObject ?: return null
        val dist = (r["distance"] as? JsonPrimitive)?.doubleOrNull ?: return null
        val dur = (r["duration"] as? JsonPrimitive)?.doubleOrNull ?: return null
        return dist / 1000 to dur / 60
    }

    override fun rates(): Convert.Rates {
        ratesCache?.let { (at, r) -> if (System.currentTimeMillis() - at < 3_600_000) return r }
        for ((url, src) in listOf("https://open.er-api.com/v6/latest/USD" to "open.er-api.com", "https://api.frankfurter.app/latest?from=USD" to "frankfurter.app (ECB)")) {
            val r = runCatching { parseRates(get(url, "application/json"), src) }.getOrNull() ?: continue
            ratesCache = System.currentTimeMillis() to r
            return r
        }
        throw IllegalArgumentException("currency rates unavailable right now")
    }

    fun parseRates(body: String, src: String): Convert.Rates? {
        val o = json.parseToJsonElement(body).jsonObject
        val rates = (o["rates"] as? JsonObject)?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.doubleOrNull?.let { k.uppercase() to it } }?.toMap() ?: return null
        if (rates.isEmpty()) return null
        val date = ((o["time_last_update_utc"] ?: o["date"]) as? JsonPrimitive)?.contentOrNull.orEmpty().take(32)
        return Convert.Rates(rates + ("USD" to 1.0), src, date)
    }

    fun parseWttr(body: String, place: String, tomorrow: Boolean): Map<String, Any?> {
        val j = runCatching { json.parseToJsonElement(body).jsonObject }.getOrElse { throw IllegalArgumentException("weather service returned no data") }
        fun s(o: JsonObject?, k: String) = (o?.get(k) as? JsonPrimitive)?.contentOrNull
        fun desc(o: JsonObject?) = ((o?.get("weatherDesc") as? JsonArray)?.firstOrNull() as? JsonObject)?.let { s(it, "value") }.orEmpty().trim()
        val cur = (j["current_condition"] as? JsonArray)?.firstOrNull() as? JsonObject
        val days = (j["weather"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        if (days.isEmpty()) throw IllegalArgumentException("no forecast for $place")
        val d = days[minOf(if (tomorrow) 1 else 0, days.size - 1)]
        val hours = (d["hourly"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
        val rain = hours.maxOfOrNull { s(it, "chanceofrain")?.toIntOrNull() ?: 0 } ?: 0
        val mid = hours.filter { s(it, "time") in setOf("900", "1200", "1500", "1800") }.ifEmpty { hours }
        val dayDesc = mid.map { desc(it) }.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key
        val area = (((j["nearest_area"] as? JsonArray)?.firstOrNull() as? JsonObject)?.get("areaName") as? JsonArray)?.firstOrNull()?.let { s(it as? JsonObject, "value") } ?: place
        val out = linkedMapOf<String, Any?>("place" to place, "day" to if (tomorrow) "tomorrow" else "today", "high" to "${s(d, "maxtempC")}°C",
            "low" to "${s(d, "mintempC")}°C", "rain_chance" to "$rain%", "conditions" to dayDesc, "source" to "wttr.in", "area_matched" to area)
        if (!tomorrow) {
            out["now"] = "${s(cur, "temp_C")}°C, ${desc(cur).lowercase()}"
            out["feels_like"] = "${s(cur, "FeelsLikeC")}°C"
            out["summary"] = "$place now: ${out["now"]} (feels ${out["feels_like"]}); today ${out["low"]} to ${out["high"]}, ${out["rain_chance"]} chance of rain."
        } else {
            out["summary"] = "$place tomorrow: ${dayDesc.orEmpty().lowercase()}, ${out["low"]} to ${out["high"]}, ${out["rain_chance"]} chance of rain."
        }
        return out
    }

    fun parseRss(body: String, n: Int, bbc: Boolean): List<Pair<String, String>> {
        val out = ArrayList<Pair<String, String>>()
        for (m in Regex("<item>(.*?)</item>", RegexOption.DOT_MATCHES_ALL).findAll(body).take(n * 3)) {
            val item = m.groupValues[1]
            val tm = Regex("<title>(?:<!\\[CDATA\\[)?(.*?)(?:]]>)?</title>", RegexOption.DOT_MATCHES_ALL).find(item) ?: continue
            var t = WebParse.unescape(tm.groupValues[1].replace(Regex("<[^>]+>"), "")).trim()
            var src = ""
            Regex("<source[^>]*>(.*?)</source>", RegexOption.DOT_MATCHES_ALL).find(item)?.let { ms ->
                src = WebParse.unescape(ms.groupValues[1]).trim()
                t = t.replace(Regex("\\s+-\\s+" + Regex.escape(src) + "$"), "")
            } ?: run { if (bbc) src = "BBC" }
            if (t.isNotEmpty() && out.none { it.first == t }) out += t.take(140) to src.take(40)
            if (out.size == n) break
        }
        return out
    }

    fun parseNominatim(body: String): Triple<Double, Double, String>? {
        val a = runCatching { json.parseToJsonElement(body).jsonArray }.getOrNull() ?: return null
        val o = a.firstOrNull() as? JsonObject ?: return null
        val lat = (o["lat"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull() ?: return null
        val lon = (o["lon"] as? JsonPrimitive)?.contentOrNull?.toDoubleOrNull() ?: return null
        val name = (o["display_name"] as? JsonPrimitive)?.contentOrNull.orEmpty().split(", ").take(3).joinToString(", ")
        return Triple(lat, lon, name)
    }

    fun parsePhoton(body: String): Triple<Double, Double, String>? {
        val o = runCatching { json.parseToJsonElement(body).jsonObject }.getOrNull() ?: return null
        val f = (o["features"] as? JsonArray)?.firstOrNull() as? JsonObject ?: return null
        val c = ((f["geometry"] as? JsonObject)?.get("coordinates") as? JsonArray) ?: return null
        val lon = (c.getOrNull(0) as? JsonPrimitive)?.doubleOrNull ?: return null
        val lat = (c.getOrNull(1) as? JsonPrimitive)?.doubleOrNull ?: return null
        val pr = f["properties"] as? JsonObject
        val name = listOf("name", "city", "country").mapNotNull { (pr?.get(it) as? JsonPrimitive)?.contentOrNull }.joinToString(", ")
        return Triple(lat, lon, name)
    }

    companion object {
        const val UA_APP = "SeroCoachAndroid/0.3 (personal smartglasses assistant)"
    }
}
