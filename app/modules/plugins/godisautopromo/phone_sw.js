/* Hinweis aufs Handy. Der Server schickt keinen Inhalt mit: Was passiert ist, wird mit der Anmeldung der Seite nachgefragt. */
const EN = new URL(self.location.href).searchParams.get("lang") === "en";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
const TX = EN ? {
  ready: ["TikTok video is ready", "Tap, watch, post. Text and hashtags are already filled in."],
  published: ["It is on TikTok", "Your video was posted."],
  failed: ["TikTok post did not work", "Tap to see why and try again."],
  unknown: ["TikTok: result unclear", "Please check in TikTok first whether the video is already there."],
  test: ["Test notification", "Notifications work on this phone."],
  other: ["News about your TikTok video", "Tap to see it."]
} : {
  ready: ["TikTok-Video ist fertig", "Antippen, ansehen, posten. Text und Hashtags sind schon drin."],
  published: ["Ist auf TikTok", "Dein Video wurde gepostet."],
  failed: ["TikTok-Post hat nicht geklappt", "Antippen, um den Grund zu sehen und es nochmal zu versuchen."],
  unknown: ["TikTok: Ergebnis unklar", "Bitte erst in TikTok nachsehen, ob das Video schon da ist."],
  test: ["Probehinweis", "Hinweise funktionieren auf diesem Handy."],
  other: ["Neues zu deinem TikTok-Video", "Antippen zum Ansehen."]
};
async function notice() {
  let kind = "other", body = "";
  try {
    const r = await fetch(new URL("../api/godisautopromo/phone", self.location.href), {cache: "no-store", credentials: "same-origin", signal: AbortSignal.timeout(8000)});
    const d = await r.json(), n = d.notice || {};
    if (Object.hasOwn(TX, n.kind)) kind = n.kind;
    if (kind === "published") body = ((d.jobs || []).find(j => j.id === n.id) || {}).headline || "";
  } catch (e) { /* nicht erreichbar oder abgemeldet: allgemeiner Text */ }
  return self.registration.showNotification(TX[kind][0], {body: body ? `${TX[kind][1]} „${body}“` : TX[kind][1],
    tag: "autopromo", renotify: true, icon: new URL("../static/img/app.png", self.location.href).href});
}
self.addEventListener("push", e => e.waitUntil(notice()));
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL("phone", self.registration.scope).href;
  e.waitUntil(self.clients.matchAll({type: "window", includeUncontrolled: true}).then(list => {
    const open = list.find(c => c.url.split(/[?#]/)[0] === url);
    return open ? open.focus() : self.clients.openWindow(url);
  }));
});
