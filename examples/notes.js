// 便签插件的前端一半：只报名字和版本，页面由站点传进来
import { definePlugin } from 'eavekit-web'

export const notesPlugin = ({ blocks = [] } = {}) => definePlugin({ name: 'notes', protocol: '0.1', blocks })
