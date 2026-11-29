export const mountLabels = {left: "左轨", center: "中轨", right: "右轨"};
export const feedLabels = {flat: "平球", topspin: "上旋"};
export const states = {draft: "待标定", locked: "已锁定", handed: "已交教练", retired: "已退役"};
export const periodLabels = {one: "第一课时", two: "第二课时", three: "第三课时", four: "第四课时"};
export const orderStates = {queued: "排队中", blocked: "有区打不到", scheduled: "已占机"};

export const coordinate = value => Number(value).toFixed(1);
export const dateLabel = value => value ? value.replace("T"," ").slice(0,16) + " UTC" : "—";
export const dayLabel = value => value ? String(value).slice(0, 10) : "—";
