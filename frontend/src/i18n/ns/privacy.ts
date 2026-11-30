/** Privacy page strings (Requirements 16.12 to 16.14). Plain wording; claims no more privacy than is true. */
export const en = {
  "privacy.intro": "Only these four things leave your phone:",
  "privacy.listLabel": "What leaves your phone",
  "privacy.item.server":
    "Requests to the Revenant Ledger server. The entries, customers, reminders and questions you work with are sent to the server and stored there.",
  "privacy.item.vision":
    "The page photo. The server sends the photo of your ledger page to the Google Gemini vision model so it can read the writing.",
  "privacy.item.whatsapp":
    "The WhatsApp link. Only when you tap it, WhatsApp opens with the reminder message. Sending it is your choice, inside WhatsApp.",
  "privacy.item.speech":
    "Your voice, only when you use voice. Your browser may send it to its own speech service (for example Google in Chrome) to turn it into text.",
  "privacy.noTracking": "The app has no analytics, advertising or tracking code.",
  "privacy.demo": "In Demo Mode the app sends no data anywhere. It uses sample data that is built into the app.",
} as const;
export const ur: Record<keyof typeof en, string> = {
  "privacy.intro": "آپ کے فون سے صرف یہ چار چیزیں باہر جاتی ہیں:",
  "privacy.listLabel": "آپ کے فون سے کیا باہر جاتا ہے",
  "privacy.item.server":
    "ریوینینٹ لیجر سرور کو درخواستیں۔ جن اندراجات، گاہکوں، یاد دہانیوں اور سوالوں پر آپ کام کرتے ہیں وہ سرور کو بھیجے جاتے ہیں اور وہاں محفوظ ہوتے ہیں۔",
  "privacy.item.vision":
    "صفحے کی تصویر۔ سرور آپ کے کھاتے کے صفحے کی تصویر گوگل جیمنائی کے تصویر پڑھنے والے ماڈل کو بھیجتا ہے تاکہ وہ لکھائی پڑھ سکے۔",
  "privacy.item.whatsapp":
    "واٹس ایپ لنک۔ صرف جب آپ اسے دبائیں، واٹس ایپ یاد دہانی کے پیغام کے ساتھ کھلتا ہے۔ پیغام بھیجنا آپ کا فیصلہ ہے، واٹس ایپ کے اندر۔",
  "privacy.item.speech":
    "آپ کی آواز، صرف جب آپ آواز استعمال کریں۔ آپ کا براؤزر اسے لکھائی میں بدلنے کے لیے اپنی آواز کی سروس کو بھیج سکتا ہے (مثلاً کروم میں گوگل)۔",
  "privacy.noTracking": "ایپ میں کوئی تجزیاتی، اشتہاری یا نگرانی کا کوڈ نہیں ہے۔",
  "privacy.demo": "ڈیمو موڈ میں ایپ کہیں بھی کوئی ڈیٹا نہیں بھیجتی۔ یہ ایپ میں موجود نمونے کا ڈیٹا استعمال کرتی ہے۔",
};
export const roman: Record<keyof typeof en, string> = {
  "privacy.intro": "Aap ke phone se sirf yeh chaar cheezen bahar jati hain:",
  "privacy.listLabel": "Aap ke phone se kya bahar jata hai",
  "privacy.item.server":
    "Revenant Ledger server ko requests. Jin entries, gahakon, yaad dihaniyon aur sawalon par aap kaam karte hain woh server ko bheje jate hain aur wahan mehfooz hote hain.",
  "privacy.item.vision":
    "Safhe ki tasveer. Server aap ke khate ke safhe ki tasveer Google Gemini ke tasveer parhne wale model ko bhejta hai taake woh likhai parh sake.",
  "privacy.item.whatsapp":
    "WhatsApp link. Sirf jab aap isay dabayen, WhatsApp yaad dihani ke paigham ke saath khulta hai. Paigham bhejna aap ka faisla hai, WhatsApp ke andar.",
  "privacy.item.speech":
    "Aap ki awaz, sirf jab aap awaz istemal karein. Aap ka browser isay likhai mein badalne ke liye apni awaz ki service ko bhej sakta hai (maslan Chrome mein Google).",
  "privacy.noTracking": "App mein koi analytics, ishtehar ya nigrani ka code nahin hai.",
  "privacy.demo": "Demo Mode mein app kahin bhi koi data nahin bhejti. Yeh app mein mojood namoone ka data istemal karti hai.",
};
