// 便签插件的前端一半：只报名字、版本和菜单，页面由站点传进来
import { definePlugin } from 'eavekit-web'

export const notesPlugin = ({ menus = [] } = {}) => definePlugin({ name: 'notes', protocol: '0.1', menus })
