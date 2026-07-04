document.getElementById("loginbtn").addEventListener("click",async function(event){
    event.preventDefault()
    const email = document.getElementById("email").value
    const password = document.getElementById("password").value
    const response = await fetch("http://localhost:8000/login",{
        method:"POST",
        headers:{
            "Content-Type":"application/json"},
        body:JSON.stringify({email,password})
    })
    const data = await response.json()
    console.log(data)

    if (response.ok){
        localStorage.setItem("access_token",data.access_token)
        window.location.href = "dashboard.html"
    }
    else{
        console.log("Login failed:",data)
    }

    
})
