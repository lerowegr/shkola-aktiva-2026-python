import DemoBar from "@/components/app/DemoBar.vue";
import NotificationBell from "@/components/app/NotificationBell.vue";
import UpdateBar from "@/components/app/UpdateBar.vue";
import { usePush } from "@/composables/usePush";
import { autoMount } from "@/islands/mount";
import { registerServiceWorker } from "@/shared/pwa";

/**
 * PWA-обвязка всех страниц: регистрация /sw.js в режиме prompt, баннер
 * обновления, демо-полоса. Экспортирует usePush/NotificationBell для
 * будущих страниц кабинета (тикеты 28/29).
 */
void registerServiceWorker();
autoMount({ UpdateBar, DemoBar, NotificationBell });

export { usePush, DemoBar, NotificationBell, UpdateBar };
