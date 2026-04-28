function save() {
    let data = [];

    $("#table tr:gt(0)").each(function() {
        let care = $(this).find("td").eq(0).text();
        let rate = $(this).find("td").eq(1).text();

        data.push({care_level: care, rate: rate});
    });

    fetch("/save-care", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(data)
    })
    .then((res) => res.json())
    .then((res) => {
        alert("Saved");
        if (res.next) {
            window.location.href = res.next;
        }
    });
}