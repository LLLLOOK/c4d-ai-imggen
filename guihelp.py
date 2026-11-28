# -*- coding: utf-8 -*-
"""GeUserArea 挂载兼容层：2024+ 正确姿势是先 AddUserArea 建控件再 AttachUserArea 分配。"""
import c4d


def attach_area(dlg, area, aid, flags, log, w=0, h=0):
    try:
        added = dlg.AddUserArea(aid, flags, w, h)
        ok = dlg.AttachUserArea(area, aid)
        log("UA add=%r attach=%r id=%s" % (added, ok, aid))
        if ok:
            return "UA"
    except Exception as e:
        log("UA err id=%s %s" % (aid, e))
    try:
        if dlg.AttachUserArea(area, aid, flags):
            log("attach A3 ok id=%s" % aid)
            return "A3"
    except Exception as e:
        log("attach A3 err id=%s %s" % (aid, e))
    log("attach FAIL id=%s" % aid)
    return None
