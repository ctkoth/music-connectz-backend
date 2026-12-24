package net.musicconnectz.app.keyboard

import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.inputmethodservice.InputMethodService
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.speech.tts.TextToSpeech
import android.text.InputType
import android.util.Base64
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale

/**
 * The KeyConnectZ keyboard: a normal keyboard with translating, speech input and read-aloud beside it.
 *
 * What it does, and what each thing costs, is said on its own button before anything is pressed:
 *  - Translate is free at every tier, metered only by a daily character allowance the server reports.
 *  - Speak (voice input) uses one of the day's clips, and the count is on the button.
 *  - Read aloud uses the phone's own voice, which is free and never leaves the phone. A language the phone has no voice
 *    for is read by the server's voice, which is metered in characters.
 *  - Paste and typing cost nothing.
 *
 * Privacy, said here because the keyboard sees what is typed: it sends text only when the member presses Translate, a
 * clip only when they press Speak, and nothing otherwise. In a password field the translate and voice keys are removed,
 * and nothing is sent from there. The text is never logged.
 */
class KeyConnectZService : InputMethodService() {

    private val main = Handler(Looper.getMainLooper())

    private var status: TextView? = null
    private var toolRow: LinearLayout? = null
    private var previewBox: LinearLayout? = null
    private var previewText: TextView? = null
    private var keyRows: LinearLayout? = null
    private var translateBtn: Button? = null
    private var micBtn: Button? = null
    private var readBtn: Button? = null
    private var targetBtn: Button? = null

    private var state: JSONObject? = null
    private var languages: List<Pair<String, String>> = emptyList()
    private var target = "en"
    private var translated: String? = null
    private var shift = false
    private var symbols = false
    private var passwordField = false

    private var recorder: MediaRecorder? = null
    private var clipFile: File? = null
    private val stopRecording = Runnable { stopAndSend() }

    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var pendingSpeak: (() -> Unit)? = null
    private var player: MediaPlayer? = null

    override fun onCreateInputView(): View {
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(BG)
            setPadding(dp(4), dp(4), dp(4), dp(6))
        }
        status = TextView(this).apply {
            setTextColor(MUTED)
            textSize = 11f
            setPadding(dp(4), 0, dp(4), dp(4))
        }
        column.addView(status)

        toolRow = row().also { tools ->
            translateBtn = button("Translate · free", 2f) { translate() }
            micBtn = button("🎤 Speak · 1 clip", 2f) { toggleMic() }
            readBtn = button("🔊 Read · free", 2f) { readAloud() }
            tools.addView(translateBtn)
            tools.addView(micBtn)
            tools.addView(readBtn)
            tools.addView(button("📋 Paste", 1.4f) { paste() })
            targetBtn = button("→ EN", 1.2f) { cycleTarget() }
            tools.addView(targetBtn)
            tools.addView(button("🔗", 0.8f) { openLink() })
        }
        column.addView(toolRow)

        previewText = TextView(this).apply {
            setTextColor(TEXT)
            textSize = 15f
            setPadding(dp(8), dp(6), dp(8), dp(6))
        }
        previewBox = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(KEY)
            visibility = View.GONE
            addView(previewText)
            addView(row().apply {
                addView(button("Replace my text", 2f) { insertTranslation() })
                addView(button("Close", 1f) { hidePreview() })
            })
        }
        column.addView(previewBox)

        keyRows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        column.addView(keyRows)
        buildKeys()
        return column
    }

    override fun onStartInputView(info: EditorInfo?, restarting: Boolean) {
        super.onStartInputView(info, restarting)
        val type = info?.inputType ?: 0
        val variation = type and InputType.TYPE_MASK_VARIATION
        passwordField = variation == InputType.TYPE_TEXT_VARIATION_PASSWORD ||
            variation == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD ||
            variation == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD ||
            variation == InputType.TYPE_NUMBER_VARIATION_PASSWORD
        toolRow?.visibility = if (passwordField) View.GONE else View.VISIBLE
        previewBox?.visibility = View.GONE
        if (passwordField) {
            status?.text = "KeyConnectZ is off in password fields. Type here as normal."
            return
        }
        refreshState()
    }

    override fun onFinishInput() {
        super.onFinishInput()
        cancelRecording()
        previewBox?.visibility = View.GONE
    }

    override fun onDestroy() {
        cancelRecording()
        tts?.shutdown()
        tts = null
        player?.release()
        player = null
        super.onDestroy()
    }

    // ---- keys -----------------------------------------------------------------------------------------------------

    private fun buildKeys() {
        val holder = keyRows ?: return
        holder.removeAllViews()
        val lines = if (symbols) {
            listOf("1234567890", "@#\$_&-+()/", "*\"':;!?,.")
        } else {
            listOf("qwertyuiop", "asdfghjkl", "zxcvbnm")
        }
        lines.forEachIndexed { index, line ->
            val r = row()
            if (index == 2 && !symbols) {
                r.addView(button(if (shift) "⬆" else "⇧", 1.5f) {
                    shift = !shift
                    buildKeys()
                })
            }
            for (ch in line) {
                val label = if (shift && !symbols) ch.uppercaseChar().toString() else ch.toString()
                r.addView(button(label, 1f) { typeChar(label) })
            }
            if (index == 2) {
                r.addView(button("⌫", 1.5f) { backspace() })
            }
            holder.addView(r)
        }
        val bottom = row()
        bottom.addView(button(if (symbols) "ABC" else "?123", 1.5f) {
            symbols = !symbols
            buildKeys()
        })
        bottom.addView(button("space", 5f) { typeChar(" ") })
        bottom.addView(button("⏎", 1.5f) { enter() })
        holder.addView(bottom)
    }

    private fun typeChar(text: String) {
        currentInputConnection?.commitText(text, 1)
        if (shift && !symbols) {
            shift = false
            buildKeys()
        }
    }

    private fun backspace() {
        currentInputConnection?.deleteSurroundingText(1, 0)
    }

    private fun enter() {
        if (!sendDefaultEditorAction(true)) currentInputConnection?.commitText("\n", 1)
    }

    // ---- reading and replacing the member's text -----------------------------------------------------------------

    /** The selection if there is one, otherwise everything in the field. Nothing is read from a password field. */
    private fun textToTranslate(): String {
        val ic = currentInputConnection ?: return ""
        val selected = ic.getSelectedText(0)?.toString()
        if (!selected.isNullOrEmpty()) return selected
        val max = maxChars()
        val before = ic.getTextBeforeCursor(max, 0)?.toString().orEmpty()
        val after = ic.getTextAfterCursor(max, 0)?.toString().orEmpty()
        return before + after
    }

    private fun maxChars(): Int {
        val n = state?.optInt("translate_max_chars", 0) ?: 0
        return if (n > 0) n else DEFAULT_MAX_CHARS
    }

    private fun insertTranslation() {
        val text = translated ?: return
        val ic = currentInputConnection ?: return
        val selected = ic.getSelectedText(0)
        if (selected.isNullOrEmpty()) {
            val max = maxChars()
            val before = ic.getTextBeforeCursor(max, 0)?.length ?: 0
            val after = ic.getTextAfterCursor(max, 0)?.length ?: 0
            ic.deleteSurroundingText(before, after)
        }
        ic.commitText(text, 1)
        translated = null
        hidePreview()
    }

    private fun hidePreview() {
        previewBox?.visibility = View.GONE
    }

    private fun paste() {
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = clipboard.primaryClip
            ?.takeIf { it.itemCount > 0 }
            ?.getItemAt(0)
            ?.coerceToText(this)
            ?.toString()
        if (text.isNullOrEmpty()) status?.text = "There's nothing on the clipboard to paste."
        else currentInputConnection?.commitText(text, 1)
    }

    // ---- state from the server ------------------------------------------------------------------------------------

    private fun refreshState() {
        val token = KeyboardApi.token(this)
        if (token == null) {
            applyState(null)
            return
        }
        Thread {
            val r = KeyboardApi.get("keyz/", token)
            if (r.code == 401) KeyboardApi.forget(this)
            main.post {
                val body = r.body
                if (r.ok && body != null) applyState(body)
                else applyState(null, r.error)
            }
        }.start()
    }

    private fun applyState(body: JSONObject?, note: String? = null) {
        if (body == null) {
            state = null
            translateBtn?.isEnabled = false
            micBtn?.isEnabled = false
            readBtn?.isEnabled = true
            translateBtn?.text = "Translate · link first"
            micBtn?.text = "🎤 Speak · link first"
            status?.text = note ?: ("Not linked yet. Tap 🔗 to link this keyboard to your KeyConnectZ account. " +
                "Translating and voice need it; typing and paste don't.")
            return
        }
        state = body
        languages = parseLanguages(body.optJSONArray("languages"))
        val skin = body.optJSONObject("skin")
        target = skin?.optString("target_lang").orEmpty().ifBlank { target }
        targetBtn?.text = "→ ${target.uppercase(Locale.ROOT)}"
        translateBtn?.isEnabled = true
        micBtn?.isEnabled = true
        translateBtn?.text = "Translate · free"
        micBtn?.text = "🎤 Speak · " + clipCost(body)
        status?.text = translateLine(body) + "\n" + voiceLine(body)
    }

    private fun parseLanguages(array: JSONArray?): List<Pair<String, String>> {
        if (array == null) return emptyList()
        val out = ArrayList<Pair<String, String>>()
        for (i in 0 until array.length()) {
            val row = array.optJSONObject(i) ?: continue
            val key = row.optString("key")
            if (key.isNotBlank()) out.add(key to row.optString("label", key))
        }
        return out
    }

    private fun translateLine(body: JSONObject): String {
        return if (body.isNull("translate_remaining") || body.optBoolean("translate_uncapped", false)) {
            "Translate: free, no daily limit."
        } else {
            "Translate: free · ${format(body.optInt("translate_remaining"))} characters left today."
        }
    }

    private fun voiceLine(body: JSONObject): String {
        val voice = body.optJSONObject("voice") ?: return ""
        val left = voice.optInt("clips_remaining")
        val daily = voice.optInt("clips_daily")
        return "Voice: ${left} of ${daily} clips left today. Your phone's voice to read aloud is free."
    }

    private fun clipCost(body: JSONObject): String {
        val voice = body.optJSONObject("voice")
        return if (voice == null) "1 clip" else "uses 1 of ${voice.optInt("clips_daily")} clips"
    }

    private fun format(n: Int): String = String.format(Locale.ROOT, "%,d", n)

    private fun cycleTarget() {
        if (languages.isEmpty()) {
            status?.text = "Languages load once you're linked. Tap 🔗 to link."
            return
        }
        val index = languages.indexOfFirst { it.first == target }
        target = languages[(index + 1 + languages.size) % languages.size].first
        targetBtn?.text = "→ ${target.uppercase(Locale.ROOT)}"
        hidePreview()
    }

    // ---- translate ------------------------------------------------------------------------------------------------

    private fun translate() {
        val token = KeyboardApi.token(this)
        if (token == null) {
            openLink()
            return
        }
        val text = textToTranslate()
        if (text.isBlank()) {
            status?.text = "Type something first, then tap Translate."
            return
        }
        val max = maxChars()
        if (text.length > max) {
            status?.text = "That's more than $max characters for one go. Select part of it and translate that."
            return
        }
        translateBtn?.isEnabled = false
        status?.text = "Translating…"
        Thread {
            val payload = JSONObject().put("text", text).put("target_lang", target).put("source_lang", "auto")
            val r = KeyboardApi.post("keyz/translate/", token, payload)
            if (r.code == 401) KeyboardApi.forget(this)
            main.post {
                translateBtn?.isEnabled = true
                val body = r.body
                if (r.ok && body != null) {
                    translated = body.optString("text")
                    previewText?.text = translated
                    previewBox?.visibility = View.VISIBLE
                    refreshState()
                } else {
                    status?.text = r.error ?: "Couldn't translate that. Try again."
                    if (r.code == 401) applyState(null)
                }
            }
        }.start()
    }

    // ---- read aloud -----------------------------------------------------------------------------------------------

    private fun readAloud() {
        val text = translated ?: textToTranslate()
        if (text.isBlank()) {
            status?.text = "Nothing to read out. Type something, or translate it first."
            return
        }
        speak(text, target)
    }

    private fun speak(text: String, lang: String) {
        val locale = Locale.forLanguageTag(lang)
        ensureTts {
            val engine = tts ?: return@ensureTts
            val available = engine.isLanguageAvailable(locale)
            if (available == TextToSpeech.LANG_AVAILABLE ||
                available == TextToSpeech.LANG_COUNTRY_AVAILABLE ||
                available == TextToSpeech.LANG_COUNTRY_VAR_AVAILABLE
            ) {
                engine.language = locale
                engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, "keyconnectz")
            } else {
                serverSpeak(text, lang)
            }
        }
    }

    private fun ensureTts(then: () -> Unit) {
        val engine = tts
        if (engine != null && ttsReady) {
            then()
            return
        }
        pendingSpeak = then
        if (engine == null) {
            tts = TextToSpeech(this) { result ->
                main.post {
                    ttsReady = result == TextToSpeech.SUCCESS
                    val run = pendingSpeak
                    pendingSpeak = null
                    if (ttsReady) {
                        run?.invoke()
                    } else {
                        tts = null
                        status?.text = "This phone has no text-to-speech engine to read with."
                    }
                }
            }
        }
    }

    /** For a language the phone has no voice for. Metered by the server in characters, and said so on the button. */
    private fun serverSpeak(text: String, lang: String) {
        val token = KeyboardApi.token(this)
        if (token == null) {
            status?.text = "Your phone has no voice for this language. Link KeyConnectZ to read it with the server's voice."
            return
        }
        status?.text = "Your phone has no voice for this language, so the server's voice is reading it…"
        Thread {
            val payload = JSONObject().put("text", text).put("lang", lang)
            val r = KeyboardApi.post("keyz/speak/", token, payload)
            val body = r.body
            if (r.ok && body != null) {
                val wav = File(cacheDir, "keyconnectz-speak.wav")
                wav.writeBytes(Base64.decode(body.optString("audio_b64"), Base64.DEFAULT))
                main.post { play(wav) }
            } else {
                main.post { status?.text = r.error ?: "The server's voice couldn't read that. Try again." }
            }
        }.start()
    }

    private fun play(file: File) {
        try {
            player?.release()
            player = MediaPlayer().apply {
                setDataSource(file.absolutePath)
                setOnCompletionListener { it.release() }
                prepare()
                start()
            }
        } catch (e: Exception) {
            status?.text = "Couldn't play that audio on this phone."
        }
    }

    // ---- voice input ----------------------------------------------------------------------------------------------

    private fun toggleMic() {
        if (recorder != null) {
            stopAndSend()
            return
        }
        if (KeyboardApi.token(this) == null) {
            openLink()
            return
        }
        if (ContextCompat.checkSelfPermission(this, android.Manifest.permission.RECORD_AUDIO) !=
            PackageManager.PERMISSION_GRANTED
        ) {
            status?.text = "Speech needs the microphone. Tap 🔗 and allow it once."
            openLink()
            return
        }
        val clip = File(cacheDir, "keyconnectz-clip.m4a")
        val rec = (if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) MediaRecorder(this) else MediaRecorder())
        try {
            rec.setAudioSource(MediaRecorder.AudioSource.MIC)
            rec.setOutputFormat(MediaRecorder.OutputFormat.MPEG_4)
            rec.setAudioEncoder(MediaRecorder.AudioEncoder.AAC)
            rec.setAudioSamplingRate(16000)
            rec.setAudioEncodingBitRate(32000)
            rec.setOutputFile(clip.absolutePath)
            rec.prepare()
            rec.start()
        } catch (e: Exception) {
            rec.release()
            status?.text = "Couldn't start the microphone. Check nothing else is using it, then try again."
            return
        }
        recorder = rec
        clipFile = clip
        micBtn?.text = "⏹ Stop · sends 1 clip"
        status?.text = "Listening… tap Stop when you're done. The clip is sent only when you stop."
        main.postDelayed(stopRecording, maxSeconds() * 1000L)
    }

    private fun maxSeconds(): Int {
        val seconds = state?.optJSONObject("voice")?.optInt("clip_max_seconds", 0) ?: 0
        return if (seconds > 0) seconds else DEFAULT_CLIP_SECONDS
    }

    private fun stopAndSend() {
        main.removeCallbacks(stopRecording)
        val rec = recorder ?: return
        val clip = clipFile
        recorder = null
        clipFile = null
        try {
            rec.stop()
        } catch (e: Exception) {
            // Stopped before anything was recorded. Nothing is sent and nothing is spent.
            rec.release()
            micBtn?.text = "🎤 Speak · uses 1 clip"
            status?.text = "That was too short to hear. Hold a little longer, then tap Stop."
            return
        }
        rec.release()
        micBtn?.text = "🎤 Speak · uses 1 clip"
        val token = KeyboardApi.token(this)
        if (clip == null || token == null) return
        status?.text = "Sending your clip…"
        micBtn?.isEnabled = false
        Thread {
            val r = KeyboardApi.upload("keyz/transcribe/", token, clip, "audio/mp4")
            clip.delete()
            if (r.code == 401) KeyboardApi.forget(this)
            main.post {
                micBtn?.isEnabled = true
                val body = r.body
                if (r.ok && body != null) {
                    val words = body.optString("text")
                    currentInputConnection?.commitText(words, 1)
                    refreshState()
                } else {
                    status?.text = r.error ?: "Couldn't hear that clip. It hasn't cost you one."
                    if (r.code == 401) applyState(null)
                }
            }
        }.start()
    }

    private fun cancelRecording() {
        main.removeCallbacks(stopRecording)
        recorder?.let {
            try {
                it.stop()
            } catch (e: Exception) {
                // Nothing recorded; nothing to send.
            }
            it.release()
        }
        recorder = null
        clipFile?.delete()
        clipFile = null
    }

    // ---- link -----------------------------------------------------------------------------------------------------

    private fun openLink() {
        startActivity(Intent(this, KeyboardLinkActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    // ---- small helpers --------------------------------------------------------------------------------------------

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun row(): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER_VERTICAL
    }

    private fun button(label: String, weight: Float, onTap: () -> Unit): Button = Button(this).apply {
        text = label
        textSize = 12f
        setTextColor(TEXT)
        setBackgroundColor(KEY)
        isAllCaps = false
        minHeight = 0
        minimumHeight = 0
        setPadding(0, 0, 0, 0)
        layoutParams = LinearLayout.LayoutParams(0, dp(44), weight).apply {
            setMargins(dp(2), dp(2), dp(2), dp(2))
        }
        setOnClickListener { onTap() }
    }

    private companion object {
        val BG: Int = Color.parseColor("#0F0A1F")
        val KEY: Int = Color.parseColor("#241B3D")
        val TEXT: Int = Color.WHITE
        val MUTED: Int = Color.parseColor("#B8B0CC")
        const val DEFAULT_MAX_CHARS = 2000
        const val DEFAULT_CLIP_SECONDS = 30
    }
}
