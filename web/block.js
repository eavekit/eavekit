// 把一块放到页面上，只管两件事：它坏了不连累别的，它知道自己在哪。没有样式，外框由站点画。
//
// <Block :block="x.block" place="side" :close="关掉弹窗" @failed="记下来" />
// 出错时发 failed：{ key, place, error }，自己不再显示，站点想说一句的写在 broken 这个插槽里，再试调 retry。
import { h, onErrorCaptured, ref, watch } from 'vue'

export const Block = {
  name: 'EavekitBlock',
  props: { block: { type: Object, required: true }, place: { type: String, required: true }, close: Function },
  emits: ['failed'],
  setup(props, { emit, slots }) {
    const broken = ref(false), turn = ref(0), retry = () => { turn.value++; broken.value = false }
    watch(() => [props.block.key, props.place], retry)
    onErrorCaptured((error) => {
      broken.value = true
      emit('failed', { key: props.block.key, place: props.place, error })
      return false // 到此为止，不往外传
    })
    return () => {
      const { block, place, close } = props
      if (broken.value) return slots.broken?.({ block, place, retry })
      // 老插件的页面不认识这两样，不给它
      return h('div', { 'data-plugin': block.plugin, 'data-place': place }, [h(block.component, { key: turn.value, ...(!block.old && { place, close }) })])
    }
  }
}
