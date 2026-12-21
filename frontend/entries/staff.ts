/**
 * Вход Vite для кабинета организатора, админки и дашбордов.
 * Прогрессивный слой app/static/staff/staff.js работает и без сборки;
 * этот вход подключает стили и Vue-острова, если интегратор собирает Vite.
 */
import "../../app/static/staff/staff.css";
import "../islands/mount.ts";
export { mountDeclaredIslands, mountIsland } from "../islands/mount.ts";
