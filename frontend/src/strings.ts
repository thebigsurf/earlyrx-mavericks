/** Hindi, Marathi and English strings for the ASHA flow. A missing Marathi string falls back to Hindi. */

export type AshaLang = "hi" | "mr";

interface Entry {
  hi: string;
  en: string;
  mr?: string;
}

export const ASHA_STRINGS = {
  todaysVisits: { hi: "आज के दौरे", en: "Today's visits", mr: "आजच्या भेटी" },
  chooseName: { hi: "अपना नाम चुनें", en: "Choose your name", mr: "तुमचे नाव निवडा" },
  reportWithoutList: {
    hi: "सूची के बिना रिपोर्ट करें: अपनी जगह चुनें",
    en: "Report without a visit list: choose your locality",
    mr: "यादीशिवाय रिपोर्ट करा: तुमचा परिसर निवडा",
  },
  noVisits: {
    hi: "अभी कोई दौरा नहीं। जब अधिकारी सूची मंज़ूर करेंगे, वह यहाँ दिखेगी।",
    en: "No visits yet. When the officer approves a list it will appear here.",
    mr: "अजून कोणतीही भेट नाही. अधिकारी यादी मंजूर करतील तेव्हा ती इथे दिसेल.",
  },
  refresh: { hi: "ताज़ा करें", en: "Refresh", mr: "पुन्हा लोड करा" },
  noInternet: { hi: "इंटरनेट नहीं है", en: "No internet", mr: "इंटरनेट नाही" },
  retry: { hi: "फिर कोशिश करें", en: "Try again", mr: "पुन्हा प्रयत्न करा" },
  recordReport: { hi: "रिपोर्ट करें", en: "Record report", mr: "रिपोर्ट करा" },
  speak: { hi: "बोलकर बताइए", en: "Speak", mr: "बोलून सांगा" },
  promptCues: {
    hi: "कितने घर देखे? बुखार, दस्त, खाँसी वाले कितने? बच्चे कितने? पानी की कोई दिक्कत?",
    en: "How many homes? How many with fever, loose motions, cough? Children? Any water problem?",
    mr: "किती घरे पाहिली? ताप, जुलाब, खोकला किती? मुले किती? पाण्याची काही अडचण?",
  },
  tapStart: { hi: "दबाकर बोलना शुरू करें", en: "Tap to start", mr: "रेकॉर्डिंग सुरू करा" },
  tapStop: { hi: "रोकने के लिए दबाएँ", en: "Tap to stop", mr: "थांबवण्यासाठी दाबा" },
  recording: { hi: "रिकॉर्डिंग चल रही है", en: "Recording", mr: "रेकॉर्डिंग सुरू आहे" },
  micDenied: {
    hi: "माइक्रोफ़ोन की अनुमति चाहिए। ब्राउज़र की सेटिंग में 'अनुमति दें' चुनें।",
    en: "We need the microphone. In your browser settings choose Allow.",
    mr: "मायक्रोफोनची परवानगी हवी. ब्राउझरच्या सेटिंगमध्ये 'परवानगी द्या' निवडा.",
  },
  micMissing: {
    hi: "इस फ़ोन पर माइक्रोफ़ोन नहीं मिला। नीचे से फ़ाइल चुनें या लिखकर बताएँ।",
    en: "No microphone found. Upload a file or type instead.",
    mr: "या फोनवर मायक्रोफोन सापडला नाही. खालून फाइल निवडा किंवा लिहून सांगा.",
  },
  uploadFile: { hi: "फ़ाइल चुनें", en: "Upload an audio file", mr: "फाइल निवडा" },
  typeInstead: { hi: "लिखकर बताएँ", en: "Type instead", mr: "लिहून सांगा" },
  typePlaceholder: { hi: "यहाँ लिखें", en: "Write here", mr: "इथे लिहा" },
  recordAgain: { hi: "दोबारा रिकॉर्ड करें", en: "Record again", mr: "पुन्हा रेकॉर्ड करा" },
  send: { hi: "भेजें", en: "Send", mr: "पाठवा" },
  listening: { hi: "सुन रहे हैं...", en: "Listening", mr: "ऐकत आहोत..." },
  sendFailed: {
    hi: "भेज नहीं पाए। आपकी रिकॉर्डिंग सुरक्षित है।",
    en: "Could not send. Your recording is kept.",
    mr: "पाठवता आले नाही. तुमचे रेकॉर्डिंग सुरक्षित आहे.",
  },
  isThisRight: { hi: "क्या यह सही है?", en: "Is this right?", mr: "हे बरोबर आहे का?" },
  homes: { hi: "घर देखे", en: "Homes visited", mr: "घरे पाहिली" },
  fever: { hi: "बुखार", en: "Fever", mr: "ताप" },
  diarrhoea: { hi: "दस्त", en: "Diarrhoea", mr: "जुलाब" },
  cough: { hi: "खाँसी", en: "Cough", mr: "खोकला" },
  breathing: { hi: "साँस की दिक्कत", en: "Breathing", mr: "श्वासाचा त्रास" },
  rash: { hi: "चकत्ते", en: "Rash", mr: "पुरळ" },
  children: { hi: "बच्चे प्रभावित", en: "Children affected", mr: "बाधित मुले" },
  referred: { hi: "रेफर किए", en: "Referred", mr: "रेफर केले" },
  water: { hi: "पानी की समस्या", en: "Water issue", mr: "पाण्याची समस्या" },
  yes: { hi: "हाँ", en: "Yes", mr: "हो" },
  no: { hi: "नहीं", en: "No", mr: "नाही" },
  edited: { hi: "बदला गया", en: "Edited", mr: "बदलले" },
  whatYouSaid: { hi: "आपने कहा", en: "What you said", mr: "तुम्ही सांगितले" },
  showMore: { hi: "और दिखाएँ", en: "Show more", mr: "अधिक दाखवा" },
  showLess: { hi: "कम दिखाएँ", en: "Show less", mr: "कमी दाखवा" },
  pleaseCheck: { hi: "यह जाँच लें", en: "Please check", mr: "हे तपासून घ्या" },
  yesCorrect: { hi: "हाँ, सही है", en: "Yes, correct", mr: "हो, बरोबर आहे" },
  change: { hi: "बदलें", en: "Change", mr: "बदला" },
  saveChange: { hi: "सहेजें", en: "Save", mr: "जतन करा" },
  thankYou: { hi: "धन्यवाद!", en: "Thank you", mr: "धन्यवाद!" },
  reportReceived: { hi: "आपकी रिपोर्ट मिल गई", en: "Report received", mr: "रिपोर्ट मिळाली" },
  alertForArea: { hi: "इस इलाके की चेतावनी", en: "Alert for this area", mr: "या भागासाठी इशारा" },
  strengthened: { hi: "पक्की हुई", en: "Confirmed", mr: "पक्का झाला" },
  weakened: { hi: "कमज़ोर हुई", en: "Weakened", mr: "कमकुवत झाला" },
  unchanged: { hi: "वैसी ही रही", en: "No big change", mr: "तसाच राहिला" },
  noAlertChanged: { hi: "कोई चेतावनी नहीं बदली", en: "No alert changed", mr: "कोणताही इशारा बदलला नाही" },
  nextVisit: { hi: "अगला दौरा", en: "Next visit", mr: "पुढची भेट" },
  backToList: { hi: "सूची पर वापस", en: "Back to list", mr: "यादीकडे परत" },
  before: { hi: "पहले", en: "Before", mr: "आधी" },
  after: { hi: "अब", en: "Now", mr: "आता" },
  priority: { hi: "प्राथमिकता", en: "Priority", mr: "प्राधान्य" },
  switchPerson: { hi: "नाम बदलें", en: "Not you?", mr: "नाव बदला" },
  lastDays: { hi: "पिछले 14 दिन की रिपोर्ट", en: "Your last 14 days", mr: "मागील 14 दिवसांच्या रिपोर्ट" },
  dayCol: { hi: "दिन", en: "Day", mr: "दिवस" },
  noHistory: { hi: "अभी कोई पुरानी रिपोर्ट नहीं।", en: "No earlier reports yet.", mr: "अजून कोणतीही जुनी रिपोर्ट नाही." },
  playback: { hi: "सुनें", en: "Play back", mr: "ऐका" },
  step: { hi: "चरण", en: "Step", mr: "टप्पा" },
  checkThis: { hi: "यह जाँचें", en: "Check this", mr: "हे तपासा" },
  changesSent: { hi: "आपके बदलाव भी भेजे जाएँगे।", en: "Your changes will be sent too.", mr: "तुमचे बदलही पाठवले जातील." },
  /** `{n}` is the number of cases. */
  alertStronger: {
    hi: "आपके {n} मामलों से चेतावनी और पक्की हुई।",
    en: "Your {n} cases made the alert stronger.",
    mr: "तुमच्या {n} रुग्णांमुळे इशारा अधिक पक्का झाला.",
  },
  alertWeaker: { hi: "आपकी रिपोर्ट से चेतावनी कमज़ोर हुई।", en: "Your report weakened the alert.", mr: "तुमच्या रिपोर्टमुळे इशारा कमकुवत झाला." },
  reportRecorded: { hi: "आपकी रिपोर्ट दर्ज हो गई।", en: "Your report is recorded.", mr: "तुमची रिपोर्ट नोंदवली गेली." },
  demoMode: {
    hi: "डेमो मोड: बोलिए या लिखिए। आपकी बात नीचे लिखी दिखेगी, फिर भेजिए।",
    en: "Demo mode: speak or type. What you say appears below, then send it.",
    mr: "डेमो मोड: बोला किंवा लिहा. तुमचे बोलणे खाली लिहिलेले दिसेल, मग पाठवा.",
  },
} satisfies Record<string, Entry>;

export type AshaKey = keyof typeof ASHA_STRINGS;

/** Primary text in her language, English beneath. */
export function tr(key: AshaKey, lang: AshaLang): { primary: string; secondary: string; lang: AshaLang } {
  const entry: Entry = ASHA_STRINGS[key];
  const primary = lang === "mr" ? (entry.mr ?? entry.hi) : entry.hi;
  return { primary, secondary: entry.en, lang: lang === "mr" && entry.mr ? "mr" : "hi" };
}

export const SYMPTOM_KEYS = ["fever", "diarrhoea", "cough", "breathing", "rash", "children", "referred"] as const;

export const SIMULATED_NOTICE = "Simulated demo data. Chemist orders and 90-day history are simulated, no real patients or people.";
