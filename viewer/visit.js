// Counts the viewer's visit in zeikar.dev's own GA4 property. It runs in visit.html's frame, where
// Google Analytics hears no click, file or edit on the viewer, and reads only the viewer's address,
// title and referrer.
(() => {
  "use strict";

  if (window.parent === window || location.hostname !== "zeikar.dev") return;
  const page = window.parent;
  const config = {
    page_location: page.location.origin + page.location.pathname + page.location.search,
    page_title: page.document.title,
    page_referrer: page.document.referrer,
  };
  try {
    // Set by opening zeikar.dev/?internal once; the property's internal-traffic filter drops it.
    if (localStorage.getItem("ga_internal") === "1") config.traffic_type = "internal";
  } catch {
    // Storage blocked: count the visit as external.
  }

  window.dataLayer = [];
  function gtag() {
    window.dataLayer.push(arguments);
  }
  gtag("js", new Date());
  gtag("config", "G-TL9N5ZKRN2", config);
  const script = document.createElement("script");
  script.async = true;
  script.src = "https://www.googletagmanager.com/gtag/js?id=G-TL9N5ZKRN2";
  document.head.append(script);
})();
