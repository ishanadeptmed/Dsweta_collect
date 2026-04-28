function addRow() {
    $("#table").append(`
        <tr>
            <td contenteditable="true"></td>
            <td contenteditable="true"></td>
            <td><button onclick="removeRow(this)">Delete</button></td>
        </tr>
    `);
}

function removeRow(btn) {
    $(btn).closest("tr").remove();
}

function save() {
    let data = [];

    $("#table tr:gt(0)").each(function() {
        let keyword = $(this).find("td").eq(0).text();
        let percent = $(this).find("td").eq(1).text();

        if (keyword.trim() !== "") {
            data.push({keyword: keyword, percent: percent});
        }
    });

    fetch("/save-payer", {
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