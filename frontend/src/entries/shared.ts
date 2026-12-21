import "@/styles/main.css";

import AppDemoBar from "@/components/app/DemoBar.vue";
import AppHeader from "@/components/app/Header.vue";
import AppMark from "@/components/app/Mark.vue";
import AppNotificationBell from "@/components/app/NotificationBell.vue";
import AppStageTimeline from "@/components/app/StageTimeline.vue";
import StaffNav from "@/components/app/StaffNav.vue";
import AppUpdateBar from "@/components/app/UpdateBar.vue";
import UiButton from "@/components/ui/Button.vue";
import UiCheckbox from "@/components/ui/Checkbox.vue";
import UiDatePicker from "@/components/ui/DatePicker.vue";
import UiDateTime from "@/components/ui/DateTime.vue";
import UiInput from "@/components/ui/Input.vue";
import UiNotice from "@/components/ui/Notice.vue";
import UiSelect from "@/components/ui/Select.vue";
import UiTextarea from "@/components/ui/Textarea.vue";
import UiTime from "@/components/ui/Time.vue";
import { autoMount } from "@/islands/mount";

/**
 * Общий вход для кабинетов и админки (тикеты 28/29): стили, UI-примитивы,
 * общие компоненты и авто-монтирование объявленных в шаблоне островов.
 * Страницы будущих тикетов импортируют компоненты и хуки отсюда же.
 */
const registry = {
  AppHeader,
  AppMark,
  AppNotificationBell,
  AppStageTimeline,
  AppUpdateBar,
  AppDemoBar,
  StaffNav,
  UiButton,
  UiCheckbox,
  UiDatePicker,
  UiDateTime,
  UiInput,
  UiNotice,
  UiSelect,
  UiTextarea,
  UiTime,
};

autoMount(registry);

export {
  AppDemoBar,
  AppHeader,
  AppMark,
  AppNotificationBell,
  AppStageTimeline,
  AppUpdateBar,
  StaffNav,
  UiButton,
  UiCheckbox,
  UiDatePicker,
  UiDateTime,
  UiInput,
  UiNotice,
  UiSelect,
  UiTextarea,
  UiTime,
};
export * from "@/composables/useAction";
export * from "@/composables/useAutosave";
export * from "@/composables/useFacultyFilter";
export * from "@/composables/usePush";
export * from "@/composables/useSession";
export * from "@/composables/useStopwatch";
export * from "@/composables/useTelegramLogin";
export * from "@/shared/api";
export * from "@/shared/config";
export * from "@/shared/pwa";
export * from "@/shared/telegram";
export * from "@/utils/moscow";
export * from "@/utils/calendar";
export * from "@/utils/avatar";
export * from "@/utils/rich-help";
