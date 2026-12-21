<script setup lang="ts" generic="T">
const props = defineProps<{ max: number; addLabel: string; title: (item: T, index: number) => string; create: () => T }>();
const items = defineModel<T[]>({ required: true });

const add = () => (items.value = [...items.value, props.create()]);
const remove = (index: number) => (items.value = items.value.filter((_, i) => i !== index));
function move(index: number, direction: -1 | 1) {
  const next = [...items.value];
  const [item] = next.splice(index, 1);
  next.splice(index + direction, 0, item as T);
  items.value = next;
}
</script>

<template>
  <div class="stack stack--sm">
    <ol v-if="items.length" class="stack stack--sm">
      <li v-for="(item, index) in items" :key="index" class="subcard stack stack--sm">
        <div class="row row--between">
          <span class="small strong truncate">{{ title(item, index) }}</span>
          <span class="row" style="gap: 0.1rem">
            <button type="button" class="icon-btn" :disabled="index === 0" :aria-label="`Выше: ${title(item, index)}`" @click="move(index, -1)">↑</button>
            <button type="button" class="icon-btn" :disabled="index === items.length - 1" :aria-label="`Ниже: ${title(item, index)}`" @click="move(index, 1)">↓</button>
            <button type="button" class="icon-btn is-danger" :aria-label="`Убрать: ${title(item, index)}`" @click="remove(index)">✕</button>
          </span>
        </div>
        <slot :item="item" :index="index" />
      </li>
    </ol>
    <button v-if="items.length < max" type="button" class="btn btn--ghost btn--sm" style="align-self: flex-start" @click="add">+ {{ addLabel }}</button>
    <p v-else class="muted small">Больше {{ max }} не поместится.</p>
  </div>
</template>
