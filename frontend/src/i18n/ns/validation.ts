/**
 * Inline validation messages for edit and upload fields (Requirements 7.5, 7.6,
 * 7.11, 8.3, 12.6, 12.15, 13.5, 15.3). Range values come from the validators.
 */
export const en = {
  "validation.amountInvalid": "This amount is not valid. Type digits only, for example 1500 or 1500.50.",
  "validation.amountRange": "Enter an amount from Rs. {min} to Rs. {max}.",
  "validation.dateEmpty": "The date is missing. Please type a date.",
  "validation.dateTooLong": "The date is too long. Use at most {max} characters.",
  "validation.yearRange": "Enter a four-digit year from {min} to {max}, or leave it blank.",
  "validation.pageNumberRange": "Enter a page number from {min} to {max}, or leave it blank.",
  "validation.customerName": "The name must have 1 to {max} characters.",
  "validation.shopNameTooLong": "The shop name can have at most {max} characters.",
} as const;

export const ur: Record<keyof typeof en, string> = {
  "validation.amountInvalid": "یہ رقم درست نہیں۔ صرف ہندسے لکھیں، جیسے 1500 یا 1500.50۔",
  "validation.amountRange": "{min} سے {max} روپے کے درمیان رقم لکھیں۔",
  "validation.dateEmpty": "تاریخ خالی ہے۔ براہِ کرم تاریخ لکھیں۔",
  "validation.dateTooLong": "تاریخ بہت لمبی ہے۔ زیادہ سے زیادہ {max} حروف لکھیں۔",
  "validation.yearRange": "{min} سے {max} کے درمیان چار ہندسوں کا سال لکھیں، یا خالی چھوڑ دیں۔",
  "validation.pageNumberRange": "{min} سے {max} کے درمیان صفحہ نمبر لکھیں، یا خالی چھوڑ دیں۔",
  "validation.customerName": "نام میں 1 سے {max} حروف ہونے چاہئیں۔",
  "validation.shopNameTooLong": "دکان کا نام زیادہ سے زیادہ {max} حروف کا ہو سکتا ہے۔",
};

export const roman: Record<keyof typeof en, string> = {
  "validation.amountInvalid": "Yeh raqam durust nahin. Sirf hindsay likhein, jaise 1500 ya 1500.50.",
  "validation.amountRange": "Rs. {min} se Rs. {max} ke darmiyan raqam likhein.",
  "validation.dateEmpty": "Tareekh khaali hai. Tareekh likhein.",
  "validation.dateTooLong": "Tareekh bohat lambi hai. Zyada se zyada {max} huroof likhein.",
  "validation.yearRange": "Saal {min} se {max} ke darmiyan chaar hindson mein likhein, ya khaali chhor dein.",
  "validation.pageNumberRange": "Safha number {min} se {max} ke darmiyan likhein, ya khaali chhor dein.",
  "validation.customerName": "Naam mein 1 se {max} huroof hone chahiye.",
  "validation.shopNameTooLong": "Dukaan ka naam zyada se zyada {max} huroof ka ho sakta hai.",
};
