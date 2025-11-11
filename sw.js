const CACHE_NAME = 'whistlestop-cache-v4'; // Changed from v3 to v4

// All the files your app needs to run offline
const urlsToCache = [
  // Your HTML pages
  '/',
  '/index.html',
  'app-main.html',
  'friends.html', 
  'history.html',
  '/app.html',
  '/features.html',
  '/about.html',
  '/helplines.html',
  '/login.html',
  '/profile.html',

  // --- AUDIO FILES UPDATED ---
  'ringtone.mp3',
  'fake-call-audio-female.mp3', // NEW
  'fake-call-audio-male.mp3',   // NEW
  // 'fake-call-audio.mp3', // REMOVED

  // External CSS
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css',
  'https://fonts.googleapis.com/css2?family=Playfair+Display:wght@900&family=Lora:wght@400;700&display=swap',
  'httpsopen://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css',

  // External JS
  'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js',
  'https://cdn.tailwindcss.com',
  'https://cdn.jsdelivr.net/npm/canvas-confetti@1.9.2/dist/confetti.browser.min.js'
];

// Event: Install
// Caches all the app shell files
self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => {
        console.log('Opened cache');
        return cache.addAll(urlsToCache);
      })
  );
});

// Event: Fetch
// Serves requests from cache first, falling back to network
self.addEventListener('fetch', event => {
  event.respondWith(
    caches.match(event.request)
      .then(response => {
        // Cache hit - return response
        if (response) {
          return response;
        }
        // Not in cache - fetch from network
        return fetch(event.request);
      }
    )
  );
});

// Event: Activate
// Deletes old caches when the new service worker activates
self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(cacheNames => {
      return Promise.all(
        cacheNames.filter(cacheName => {
          // Find all caches that are not the new one and delete them
          return cacheName.startsWith('whistlestop-cache-') &&
                 cacheName !== CACHE_NAME;
        }).map(cacheName => {
          return caches.delete(cacheName);
        })
      );
    })
  );
});