/**
 * Spoken text for "read aloud" (Requirements 6.3 to 6.5): field labels, amounts
 * as words and numbers, and balance sentences. Built by `lib/speechText.ts`.
 */
export const en = {
  "readAloud.line": "Line {n}",
  "readAloud.date": "Date",
  "readAloud.customer": "Customer",
  "readAloud.item": "Item",
  "readAloud.amount": "Amount",
  "readAloud.type": "Type",
  "readAloud.status": "Status",
  "readAloud.statusProposed": "not saved yet",
  "readAloud.statusConfirmed": "confirmed",
  "readAloud.statusRejected": "rejected",
  "readAloud.rupees": "{rupees} rupees",
  "readAloud.rupeesPaisa": "{rupees} rupees {paisa} paisa",
  "readAloud.minus": "minus {amount}",
  "readAloud.balanceDue": "{name} owes {amount}",
  "readAloud.balanceAdvance": "{name} has paid {amount} in advance",
  "readAloud.balanceClear": "{name}: nothing due",
  "readAloud.oldestUnpaid": "Oldest unpaid entry {date}, {days} days overdue",
} as const;

export const ur: Record<keyof typeof en, string> = {
  "readAloud.line": "سطر {n}",
  "readAloud.date": "تاریخ",
  "readAloud.customer": "گاہک",
  "readAloud.item": "چیز",
  "readAloud.amount": "رقم",
  "readAloud.type": "قسم",
  "readAloud.status": "حالت",
  "readAloud.statusProposed": "ابھی محفوظ نہیں",
  "readAloud.statusConfirmed": "تصدیق شدہ",
  "readAloud.statusRejected": "رد شدہ",
  "readAloud.rupees": "{rupees} روپے",
  "readAloud.rupeesPaisa": "{rupees} روپے {paisa} پیسے",
  "readAloud.minus": "منفی {amount}",
  "readAloud.balanceDue": "{name} کے ذمے {amount} ہیں",
  "readAloud.balanceAdvance": "{name} نے {amount} پیشگی دیے ہیں",
  "readAloud.balanceClear": "{name}: کچھ باقی نہیں",
  "readAloud.oldestUnpaid": "سب سے پرانا باقی اندراج {date}، {days} دن سے",
};

export const roman: Record<keyof typeof en, string> = {
  "readAloud.line": "Satar {n}",
  "readAloud.date": "Tareekh",
  "readAloud.customer": "Gahak",
  "readAloud.item": "Cheez",
  "readAloud.amount": "Raqam",
  "readAloud.type": "Qisam",
  "readAloud.status": "Halat",
  "readAloud.statusProposed": "abhi mehfooz nahin",
  "readAloud.statusConfirmed": "tasdeeq shuda",
  "readAloud.statusRejected": "radd shuda",
  "readAloud.rupees": "{rupees} rupay",
  "readAloud.rupeesPaisa": "{rupees} rupay {paisa} paisay",
  "readAloud.minus": "minus {amount}",
  "readAloud.balanceDue": "{name} ke zimme {amount} hain",
  "readAloud.balanceAdvance": "{name} ne {amount} advance diye hain",
  "readAloud.balanceClear": "{name}: kuch baqi nahin",
  "readAloud.oldestUnpaid": "Sab se purana baqi indraaj {date}, {days} din se",
};
