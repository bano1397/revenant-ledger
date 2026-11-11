/** Strings for reading aloud (Requirement 6.10) and voice input failures (Requirement 14.22). */
export const en = {
  "speech.unavailable": "Reading aloud is not available for this item.",
  "speech.inputDenied": "Microphone permission was denied. You can type your question.",
  "speech.inputNoSpeech": "No speech was heard in 10 seconds. Try again or type your question.",
  "speech.inputNetwork": "The speech service has no network. You can type your question.",
  "speech.inputFailed": "Voice input stopped. You can type your question.",
} as const;

export const ur: Record<keyof typeof en, string> = {
  "speech.unavailable": "اس چیز کو آواز میں سنانا ممکن نہیں۔",
  "speech.inputDenied": "مائیک کی اجازت نہیں ملی۔ آپ سوال لکھ سکتے ہیں۔",
  "speech.inputNoSpeech": "دس سیکنڈ میں کوئی آواز نہیں سنی۔ دوبارہ کوشش کریں یا سوال لکھیں۔",
  "speech.inputNetwork": "آواز کی سروس کو انٹرنیٹ نہیں ملا۔ آپ سوال لکھ سکتے ہیں۔",
  "speech.inputFailed": "آواز سے سوال رک گیا۔ آپ سوال لکھ سکتے ہیں۔",
};

export const roman: Record<keyof typeof en, string> = {
  "speech.unavailable": "Is cheez ko awaaz mein sunana mumkin nahin.",
  "speech.inputDenied": "Mic ki ijazat nahin mili. Aap sawal likh sakte hain.",
  "speech.inputNoSpeech": "10 second mein koi awaaz nahin suni. Dobara koshish karein ya sawal likhein.",
  "speech.inputNetwork": "Awaaz ki service ko internet nahin mila. Aap sawal likh sakte hain.",
  "speech.inputFailed": "Awaaz se sawal ruk gaya. Aap sawal likh sakte hain.",
};
