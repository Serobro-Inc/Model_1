package com.serobro.coach.brain

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.Response

/**
 * Adds the Sero hub pairing token (`X-Sero-Token`, sim/server.py --lan) to requests that go to the configured hub, and
 * ONLY to those: scheme, host and port must match the hub URL, so the token never leaks to web search, fetch_page or
 * any other host even if a client is shared. Any caller-set X-Sero-Token is stripped for non-hub hosts.
 */
class HubAuthInterceptor(
    private val hubUrl: () -> String,
    private val tokenProvider: () -> String,
) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val req = chain.request()
        val token = tokenProvider().trim()
        val hub = hubUrl().trim().toHttpUrlOrNull()
        val toHub = hub != null && req.url.scheme == hub.scheme && req.url.host.equals(hub.host, ignoreCase = true) && req.url.port == hub.port
        val out = when {
            toHub && token.isNotEmpty() -> req.newBuilder().header(HEADER, token).build()
            !toHub && req.header(HEADER) != null -> req.newBuilder().removeHeader(HEADER).build()
            else -> req
        }
        return chain.proceed(out)
    }

    companion object {
        const val HEADER = "X-Sero-Token"
    }
}
