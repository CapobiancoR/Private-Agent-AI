const nothing = async () => {};

export default { requestPermission: async () => false, deviceToken: async () => null, beginBackground: nothing, endBackground: nothing, notify: nothing };
