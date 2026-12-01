const socket = io("http://localhost:5000", {
    transports: ["websocket", "polling"]
});
let index_action = 0

socket.on("connect", () => {
    console.log("🟢 Connected to server");
});

socket.on("disconnect", () => {
    console.log("🔴 Disconnected");
});

socket.on("back-working-events-tracking", (data) => {
    console.log("data:", JSON.stringify(data));
    if (data.source === 'geonames'){
        actionProgressBarGeonames(data)
    }else{
        console.log("Nada")
    }
});

socket.onAny((event, data) => {
    console.log("EVENT RECU :", event);
    console.log(data);
});