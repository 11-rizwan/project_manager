document.getElementById("signupbtn").addEventListener("click",async function(event){
    event.preventDefault()
    const name = document.getElementById("name").value
    const email = document.getElementById("email").value
    const password = document.getElementById("password").value
    const response = await fetch("http://localhost:8000/signup",{
        method:"POST",
        headers:{
            "Content-Type":"application/json"
        },
        body:JSON.stringify({name,email,password})
    })
    
    if (response.ok){
        alert("Sign up successful! Please log in.")
        window.location.href = "index.html"
        
    }
    else{
        console.log("Sign up failed:",data)
    }
    const data = await response.json()
    console.log("response ok:",response.ok)
    console.log(data)

    
})
