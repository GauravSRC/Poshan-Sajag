// Every way voice can fail, in plain Hindi and English. Each message says what to do next.

export type VoiceCode =
  | "mic_denied" | "no_mic" | "mic_busy" | "insecure" | "offline" | "not_configured" | "provider_error"
  | "timeout" | "empty" | "rate_limited" | "no_device_speech" | "say_again" | "answer_timeout" | "no_audio";

export const VOICE_MESSAGES: Record<VoiceCode, { hi: string; en: string }> = {
  mic_denied: { hi: "माइक की अनुमति नहीं मिली। फ़ोन की सेटिंग में अनुमति दें, या टाइप करें।", en: "Microphone permission was not given. Allow it in phone settings, or type." },
  no_mic: { hi: "इस फ़ोन में माइक नहीं मिला। कृपया टाइप करें।", en: "No microphone found. Please type." },
  mic_busy: { hi: "माइक किसी और ऐप में चालू है। उसे बंद करें, या टाइप करें।", en: "The microphone is in use by another app. Close it, or type." },
  insecure: { hi: "माइक सिर्फ़ सुरक्षित (https) पते पर चलता है। कृपया टाइप करें।", en: "The microphone only works on a secure (https) address. Please type." },
  offline: { hi: "इंटरनेट नहीं है। फ़ोन की आवाज़ पहचान आज़माएँ या टाइप करें।", en: "No internet. Try the phone's speech recognition, or type." },
  not_configured: { hi: "आवाज़ सेवा चालू नहीं है। फ़ोन की आवाज़ पहचान से काम होगा।", en: "The speech service is not set up. Using the phone's own recognition." },
  provider_error: { hi: "आवाज़ सेवा उपलब्ध नहीं — फिर बोलें या टाइप करें।", en: "Speech service unavailable — speak again or type." },
  timeout: { hi: "आवाज़ सेवा ने समय पर जवाब नहीं दिया — फिर बोलें या टाइप करें।", en: "The speech service took too long — speak again or type." },
  empty: { hi: "कुछ सुनाई नहीं दिया। फ़ोन पास रखकर फिर बोलें, या टाइप करें।", en: "Nothing was heard. Hold the phone closer and try again, or type." },
  rate_limited: { hi: "बहुत सारे अनुरोध हो गए। एक मिनट बाद कोशिश करें, या टाइप करें।", en: "Too many requests. Try again in a minute, or type." },
  no_device_speech: { hi: "इस ब्राउज़र में आवाज़ पहचान नहीं है। कृपया टाइप करें।", en: "This browser has no speech recognition. Please type." },
  say_again: { hi: "फ़ोन सुन रहा है — कृपया फिर से बोलें।", en: "The phone is listening — please say it again." },
  answer_timeout: { hi: "उत्तर आने में बहुत देर हुई। फिर पूछें।", en: "The answer took too long. Please ask again." },
  no_audio: { hi: "आवाज़ नहीं चल सकी — उत्तर ऊपर पढ़ें।", en: "Audio could not play — read the answer above." },
};
