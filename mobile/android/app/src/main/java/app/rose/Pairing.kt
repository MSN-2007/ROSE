package app.rose

import java.net.URI
import java.net.URLDecoder

/** What the code in ROSE's settings holds: where the computer is, a one-time key, and the public key to trust. */
data class Invitation(val url: String, val key: String, val pin: String) {
    companion object {
        fun parse(text: String): Invitation? {
            val uri = runCatching { URI(text.trim()) }.getOrNull() ?: return null
            if (uri.scheme != "rose" || uri.host != "pair") return null
            val values = uri.rawQuery.orEmpty().split("&").filter { "=" in it }
                .associate { it.substringBefore("=") to URLDecoder.decode(it.substringAfter("="), "UTF-8") }
            val url = values["url"].orEmpty().trimEnd('/')
            val key = values["key"].orEmpty()
            // Only encrypted addresses: the key and everything after it must not travel in the open.
            val host = runCatching { URI(url) }.getOrNull()?.takeIf { it.scheme == "https" }?.host
            return if (host.isNullOrEmpty() || key.isEmpty()) null else Invitation(url, key, values["pin"].orEmpty())
        }
    }
}
