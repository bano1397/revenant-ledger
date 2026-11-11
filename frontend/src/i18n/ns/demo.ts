/**
 * Demo Mode strings (Requirement 20). The provenance texts come in two sets:
 * `*.sample` for a `sample_data` fixture (never mentions a live read) and
 * `*.live` for a `live_gemini` fixture.
 */
export const en = {
  "demo.badge": "Demo",
  "demo.source.sample": "sample data",
  "demo.source.live": "recorded from a live read",
  "demo.titlePrefix": "Demo",
  "demo.note.sample": "This is sample data built into the app. It is not your ledger.",
  "demo.note.live": "This is a recorded sample, recorded from a live read. It is not your ledger.",
  "demo.trySample": "Try with sample page",
  "demo.exit": "Exit demo",
  "demo.buildNote": "This build is a demo build.",
  "demo.loadFailed": "The sample could not be loaded. You can still take a photo or choose one from the gallery.",
  "demo.share.title": "Share the reminder",
  "demo.share.nothingSent": "Demo: nothing was sent",
  "demo.share.textHeading": "Message text",
  "demo.share.proofHeading": "Proof image",
} as const;

export const ur: Record<keyof typeof en, string> = {
  "demo.badge": "ڈیمو",
  "demo.source.sample": "نمونے کا ڈیٹا",
  "demo.source.live": "لائیو پڑھائی سے ریکارڈ شدہ",
  "demo.titlePrefix": "ڈیمو",
  "demo.note.sample": "یہ ایپ میں موجود نمونے کا ڈیٹا ہے۔ یہ آپ کا کھاتہ نہیں ہے۔",
  "demo.note.live": "یہ ریکارڈ شدہ نمونہ ہے، لائیو پڑھائی سے ریکارڈ کیا گیا۔ یہ آپ کا کھاتہ نہیں ہے۔",
  "demo.trySample": "نمونے کے صفحے سے آزمائیں",
  "demo.exit": "ڈیمو بند کریں",
  "demo.buildNote": "یہ ڈیمو بِلڈ ہے۔",
  "demo.loadFailed": "نمونہ لوڈ نہیں ہو سکا۔ آپ پھر بھی تصویر لے سکتے ہیں یا گیلری سے چن سکتے ہیں۔",
  "demo.share.title": "یاد دہانی شیئر کریں",
  "demo.share.nothingSent": "ڈیمو: کچھ نہیں بھیجا گیا",
  "demo.share.textHeading": "پیغام کی عبارت",
  "demo.share.proofHeading": "ثبوت کی تصویر",
};

export const roman: Record<keyof typeof en, string> = {
  "demo.badge": "Demo",
  "demo.source.sample": "sample data",
  "demo.source.live": "live read se record kiya gaya",
  "demo.titlePrefix": "Demo",
  "demo.note.sample": "Yeh app mein mojood sample data hai. Yeh aap ka khata nahin hai.",
  "demo.note.live": "Yeh record kiya gaya sample hai, live read se record kiya gaya. Yeh aap ka khata nahin hai.",
  "demo.trySample": "Sample safhe se azmaein",
  "demo.exit": "Demo band karein",
  "demo.buildNote": "Yeh demo build hai.",
  "demo.loadFailed": "Sample load nahin ho saka. Aap phir bhi tasveer le sakte hain ya gallery se chun sakte hain.",
  "demo.share.title": "Yaad dihani share karein",
  "demo.share.nothingSent": "Demo: kuch nahin bheja gaya",
  "demo.share.textHeading": "Paigham ki ibarat",
  "demo.share.proofHeading": "Saboot ki tasveer",
};
