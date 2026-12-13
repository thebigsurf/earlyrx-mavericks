/** Hindi, Marathi and English strings for the ASHA flow. Marathi falls back to Hindi. */

export type AshaLang = "hi" | "mr";

interface Entry {
  hi: string;
  en: string;
  mr?: string;
}

export const ASHA_STRINGS = {
  todaysVisits: { hi: "आज की विज़िट", en: "Today's home visits", mr: "आजच्या गृहभेटी" },
  chooseName: { hi: "अपना नाम चुनें", en: "Choose your name", mr: "तुमचे नाव निवडा" },
  reportWithoutList: {
    hi: "सूची के बिना रिपोर्ट करें: अपनी जगह चुनें",
    en: "Report without a visit list: choose your locality",
    mr: "यादीशिवाय रिपोर्ट करा: तुमचा परिसर निवडा",
  },
  noVisits: {
    hi: "अभी कोई विज़िट नहीं। जब ऑफ़िसर लिस्ट पास करेंगे, यहाँ दिखेगी।",
    en: "No visits yet. When the officer approves a list it will appear here.",
    mr: "अजून गृहभेटी नाहीत. अधिकाऱ्यांनी यादी मंजूर केली की ती इथे दिसेल.",
  },
  refresh: { hi: "ताज़ा करें", en: "Refresh", mr: "रिफ्रेश करा" },
  noInternet: { hi: "इंटरनेट नहीं है", en: "No internet", mr: "इंटरनेट नाही" },
  retry: { hi: "फिर कोशिश करें", en: "Try again", mr: "पुन्हा प्रयत्न करा" },
  recordReport: { hi: "रिपोर्ट करें", en: "Record report", mr: "रिपोर्ट करा" },
  speak: { hi: "बोलकर बताएँ", en: "Speak", mr: "बोलून सांगा" },
  promptCues: {
    hi: "कितने घर देखे? बुखार, दस्त, खाँसी वाले कितने? बच्चे कितने? पानी की कोई दिक्कत? किसी का नाम न बोलें।",
    en: "How many homes? How many with fever, loose motions, cough? Children? Any water problem? Please don't say anyone's name.",
    mr: "किती घरे पाहिली? ताप, जुलाब, खोकला किती? मुले किती? पाण्याची काही अडचण? कोणाचे नाव सांगू नका.",
  },
  tapStart: { hi: "दबाकर बोलना शुरू करें", en: "Tap to start", mr: "दाबून बोलायला सुरुवात करा" },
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
  uploadFile: { hi: "ऑडियो फ़ाइल चुनें", en: "Upload an audio file", mr: "ऑडिओ फाइल निवडा" },
  typeInstead: { hi: "लिखकर बताएँ", en: "Type instead", mr: "लिहून सांगा" },
  typePlaceholder: { hi: "जैसे: 30 घर देखे, 8 में बुखार, 3 को दस्त", en: "Like: 30 houses, 8 with fever, 3 with loose motions", mr: "जसे: 30 घरे पाहिली, 8 घरांत ताप, 3 जणांना जुलाब" },
  tryExample: { hi: "उदाहरण भरें", en: "Fill an example", mr: "उदाहरण भरा" },
  recordAgain: { hi: "दोबारा रिकॉर्ड करें", en: "Record again", mr: "पुन्हा रेकॉर्ड करा" },
  send: { hi: "भेजें", en: "Send", mr: "पाठवा" },
  listening: { hi: "सुन रहे हैं...", en: "Listening", mr: "ऐकत आहोत..." },
  sendFailed: { hi: "भेज नहीं पाए। आपकी रिकॉर्डिंग सुरक्षित है।", en: "Could not send. Your recording is kept.", mr: "पाठवता आले नाही. तुमचे रेकॉर्डिंग सुरक्षित आहे." },
  isThisRight: { hi: "क्या यह सही है?", en: "Is this right?", mr: "हे बरोबर आहे का?" },
  homes: { hi: "घर देखे", en: "Homes visited", mr: "घरे पाहिली" },
  fever: { hi: "बुखार", en: "Fever", mr: "ताप" },
  diarrhoea: { hi: "दस्त", en: "Diarrhoea", mr: "जुलाब" },
  cough: { hi: "खाँसी", en: "Cough", mr: "खोकला" },
  breathing: { hi: "साँस की दिक्कत", en: "Breathing", mr: "श्वासाचा त्रास" },
  rash: { hi: "दाने", en: "Rash", mr: "पुरळ" },
  children: { hi: "बीमार बच्चे", en: "Children affected", mr: "आजारी मुले" },
  referred: { hi: "रेफर किए", en: "Referred", mr: "रेफर केले" },
  water: { hi: "पानी की समस्या", en: "Water issue", mr: "पाण्याची समस्या" },
  yes: { hi: "हाँ", en: "Yes", mr: "हो" },
  no: { hi: "नहीं", en: "No", mr: "नाही" },
  edited: { hi: "बदला गया", en: "Edited", mr: "बदलले" },
  whatYouSaid: { hi: "आपने कहा", en: "What you said", mr: "तुम्ही सांगितले" },
  showMore: { hi: "और दिखाएँ", en: "Show more", mr: "आणखी दाखवा" },
  showLess: { hi: "कम दिखाएँ", en: "Show less", mr: "कमी दाखवा" },
  showEachDay: { hi: "हर दिन देखें", en: "Show each day", mr: "प्रत्येक दिवस पहा" },
  pleaseCheck: { hi: "यह जाँच लें", en: "Please check", mr: "हे तपासून घ्या" },
  yesCorrect: { hi: "हाँ, सही है", en: "Yes, correct", mr: "हो, बरोबर आहे" },
  change: { hi: "बदलें", en: "Change", mr: "बदला" },
  saveChange: { hi: "सेव करें", en: "Save", mr: "सेव्ह करा" },
  thankYou: { hi: "धन्यवाद!", en: "Thank you", mr: "धन्यवाद!" },
  reportReceived: { hi: "आपकी रिपोर्ट मिल गई", en: "Report received", mr: "रिपोर्ट मिळाली" },
  alertForArea: { hi: "इस इलाके की चेतावनी", en: "Alert for this area", mr: "या परिसराचा इशारा" },
  strengthened: { hi: "और पक्की हुई", en: "Strengthened", mr: "अधिक पक्का झाला" },
  weakened: { hi: "कमज़ोर हुई", en: "Weakened", mr: "कमकुवत झाला" },
  unchanged: { hi: "वैसी ही रही", en: "No big change", mr: "तसाच राहिला" },
  noAlertChanged: { hi: "कोई चेतावनी नहीं बदली", en: "No alert changed", mr: "कोणताही इशारा बदलला नाही" },
  nextVisit: { hi: "अगली विज़िट", en: "Next visit", mr: "पुढची गृहभेट" },
  backToList: { hi: "लिस्ट पर वापस", en: "Back to list", mr: "यादीकडे परत" },
  before: { hi: "पहले", en: "Before", mr: "आधी" },
  after: { hi: "अब", en: "Now", mr: "आता" },
  priority: { hi: "प्राथमिकता", en: "Priority", mr: "प्राधान्य" },
  switchPerson: { hi: "नाम बदलें", en: "Not you?", mr: "नाव बदला" },
  lastDays: { hi: "पिछले 14 दिन की रिपोर्ट", en: "Your last 14 days", mr: "मागील 14 दिवसांचे रिपोर्ट" },
  dayCol: { hi: "दिन", en: "Day", mr: "दिवस" },
  noHistory: { hi: "अभी कोई पुरानी रिपोर्ट नहीं।", en: "No earlier reports yet.", mr: "अजून जुने रिपोर्ट नाहीत." },
  playback: { hi: "सुनें", en: "Play back", mr: "ऐका" },
  savedOnPhone: {
    hi: "नेटवर्क नहीं है। रिपोर्ट फ़ोन में सुरक्षित है, नेटवर्क आते ही भेज देंगे।",
    en: "No network. Your report is saved on this phone and will be sent when the network is back.",
    mr: "नेटवर्क नाही. रिपोर्ट फोनमध्ये सुरक्षित आहे, नेटवर्क आल्यावर पाठवू.",
  },
  waitingToSend: { hi: "भेजनी बाकी रिपोर्ट", en: "Reports waiting to send", mr: "पाठवायचे बाकी रिपोर्ट" },
  sendNow: { hi: "अभी भेजें", en: "Send now", mr: "आता पाठवा" },
  sentLater: { hi: "फ़ोन में रखी रिपोर्ट भेज दी गईं", en: "Saved reports were sent", mr: "फोनमधील रिपोर्ट पाठवले" },
  savedList: {
    hi: "इंटरनेट नहीं है: यह पिछली बार की सूची है",
    en: "No internet: this is the list from last time",
    mr: "इंटरनेट नाही: ही मागच्या वेळची यादी आहे",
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
